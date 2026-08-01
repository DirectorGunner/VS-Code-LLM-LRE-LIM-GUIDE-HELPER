#!/usr/bin/env python3
"""Extract ordered architecture rules into one compact subagent-contract string.

Rule discovery may use docs/ARCHITECTURE_main_minified.md or docs/DESIGN_main_minified.md,
but extraction uses a structured HTML authority: docs/ARCHITECTURE_main.html (ARC-###, the
default) or docs/DESIGN_main.html (UIX-###, pass --source). The <li id="ARC-###"> and
<li id="UIX-###"> boundaries distinguish rule definitions from cross-reference citations
without loading unrelated prose. docs/Methods_main.html (MOO-###) is a third defining contract
using the same <li id="..."> boundaries; this extractor does NOT yet accept MOO-### identifiers.

The command is read-only and fail-closed: malformed, duplicate, missing, or duplicate-defined
identifiers produce no partial context.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = REPO_ROOT / "docs" / "ARCHITECTURE_main.html"
RULE_ID_PATTERN = re.compile(r"(?:ARC|UIX)-\d{3}\Z")
VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


class ContractSourceError(RuntimeError):
    """The architecture source cannot safely supply an exact rule catalog."""


class MissingRulesError(RuntimeError):
    """One or more requested rule identifiers do not exist in the catalog."""


@dataclass(frozen=True)
class RuleCatalog:
    """Parsed rule definitions plus source provenance."""

    source: Path
    source_sha256: str
    rules: dict[str, str]


class _RuleDefinitionParser(HTMLParser):
    """Capture only stable-ID rule definitions, never ordinary ID citations."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rules: dict[str, str] = {}
        self.duplicate_ids: set[str] = set()
        self.active_id: str | None = None
        self.active_depth = 0
        self.active_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.active_id is not None:
            if tag == "br":
                self.active_text.append(" ")
            if tag not in VOID_ELEMENTS:
                self.active_depth += 1
            return
        attributes = dict(attrs)
        candidate = attributes.get("id")
        if tag == "li" and candidate is not None and RULE_ID_PATTERN.fullmatch(candidate):
            self.active_id = candidate
            self.active_depth = 1
            self.active_text = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.active_id is not None and tag == "br":
            self.active_text.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self.active_id is None or tag in VOID_ELEMENTS:
            return
        self.active_depth -= 1
        if self.active_depth != 0:
            return
        rule_id = self.active_id
        text = re.sub(r"\s+", " ", "".join(self.active_text)).strip()
        if rule_id in self.rules:
            self.duplicate_ids.add(rule_id)
        else:
            self.rules[rule_id] = text
        self.active_id = None
        self.active_text = []

    def handle_data(self, data: str) -> None:
        if self.active_id is not None:
            self.active_text.append(data)


def parse_identifiers(values: list[str], parser: argparse.ArgumentParser) -> list[str]:
    """Parse comma-delimited or separately supplied IDs while preserving caller order."""

    identifiers: list[str] = []
    for value in values:
        for candidate in value.split(","):
            identifier = candidate.strip()
            if not identifier:
                parser.error("identifiers must not contain empty comma-delimited values")
            if RULE_ID_PATTERN.fullmatch(identifier) is None:
                parser.error(
                    f"invalid rule identifier {identifier!r}; expected ARC-### or UIX-###"
                )
            identifiers.append(identifier)

    seen: set[str] = set()
    duplicates: list[str] = []
    for identifier in identifiers:
        if identifier in seen and identifier not in duplicates:
            duplicates.append(identifier)
        seen.add(identifier)
    if duplicates:
        parser.error("duplicate rule identifier(s): " + ", ".join(duplicates))
    return identifiers


def load_rule_catalog(source: Path) -> RuleCatalog:
    """Read and parse the structured architecture authority."""

    source_bytes = source.read_bytes()
    source_text = source_bytes.decode("utf-8")
    parser = _RuleDefinitionParser()
    parser.feed(source_text)
    parser.close()
    if parser.active_id is not None:
        raise ContractSourceError(f"unclosed rule definition: {parser.active_id}")
    if parser.duplicate_ids:
        raise ContractSourceError(
            "duplicate rule definition(s): " + ", ".join(sorted(parser.duplicate_ids))
        )
    if not parser.rules:
        raise ContractSourceError("no ARC-### or UIX-### rule definitions found")
    malformed = [
        rule_id
        for rule_id, text in parser.rules.items()
        if not text.startswith(rule_id + " ")
    ]
    if malformed:
        raise ContractSourceError(
            "rule definition text does not begin with its identifier: "
            + ", ".join(sorted(malformed))
        )
    return RuleCatalog(
        source=source,
        source_sha256=hashlib.sha256(source_bytes).hexdigest(),
        rules=parser.rules,
    )


def contextify(catalog: RuleCatalog, identifiers: list[str]) -> str:
    """Return exact requested definitions in caller order as one whitespace-minified line."""

    missing = [identifier for identifier in identifiers if identifier not in catalog.rules]
    if missing:
        raise MissingRulesError("rule identifier(s) not found: " + ", ".join(missing))
    context = " ; ".join(catalog.rules[identifier] for identifier in identifiers)
    if "\n" in context or "\r" in context:
        raise ContractSourceError("context output unexpectedly contains a line break")
    return context


def build_parser() -> argparse.ArgumentParser:
    """Build the public CLI contract."""

    parser = argparse.ArgumentParser(
        description="Extract exact architecture rules in caller order as one context string.",
        epilog=(
            "Examples:\n"
            "  contract_rules_contextifier.py ARC-001,ARC-004,UIX-003\n"
            "  contract_rules_contextifier.py ARC-009 UIX-079 --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "identifiers",
        nargs="+",
        metavar="ID[,ID...]",
        help="one or more ARC-### or UIX-### identifiers; commas and separate arguments work",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="structured HTML authority (default: repository docs/ARCHITECTURE_main.html; use docs/DESIGN_main.html for UIX-### rules; docs/Methods_main.html (MOO-###) is not yet supported)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="emit context and source provenance as JSON",
    )
    return parser


def _emit_runtime_error(message: str, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"status": "ERROR", "error": message}, ensure_ascii=False), file=sys.stderr)
    else:
        print(f"error: {message}", file=sys.stderr)
    return 1


def _display_source(source: Path) -> str:
    try:
        return source.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(source)


def main(argv: list[str] | None = None) -> int:
    """Run the ordered, read-only, fail-closed extraction."""

    parser = build_parser()
    args = parser.parse_args(argv)
    identifiers = parse_identifiers(args.identifiers, parser)
    try:
        catalog = load_rule_catalog(args.source)
        context = contextify(catalog, identifiers)
    except (OSError, UnicodeError, ContractSourceError, MissingRulesError) as error:
        return _emit_runtime_error(str(error), args.as_json)

    if args.as_json:
        context_bytes = context.encode("utf-8")
        payload = {
            "status": "OK",
            "source": _display_source(catalog.source),
            "source_sha256": catalog.source_sha256,
            "identifiers": identifiers,
            "rule_count": len(identifiers),
            "context_bytes": len(context_bytes),
            "context_sha256": hashlib.sha256(context_bytes).hexdigest(),
            "context": context,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(context)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
