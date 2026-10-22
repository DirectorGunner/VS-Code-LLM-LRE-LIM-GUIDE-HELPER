"""Verify: the structural evidence that a staged candidate is exactly what its proposal declares, and conforms.

Verification trusts nothing it is handed. It checks that the inventory, proposal and candidate are sealed by the
running implementation and bound to each other, and, when asked, that the live source still matches the inventory.
It renders the proposal again and compares the candidate and every staged file. Independently of the renderer, it
rebuilds every Markdown output from source bytes and declared operations alone: each piece's source range is a unit,
a part, a table header or a reference definition of its source, each edit is a declared removal or repair applied to
the exact text it names, each rewrite replaces the text it records, and separators are line endings, so every output
byte traces to a source unit, a repair's after text, a rewritten link, a copied definition or a repeated table header.

It then checks the repair kinds (a ``layout`` repair changes only whitespace, a ``label`` repair only a fence's
language, and neither changes a unit's blocks or breaks code a parser read), each at the position it names; that a
restructure's parts are the engine's split of its unit's text after the unit's other edits (``splitting``); that a
content repair a review fix made keeps to prose (``content_kept``); every generated and Markdown output's encoding,
line endings and line limit, empty and heading-only outputs, unclosed fences the source did not hold, placeholders
outside a skill root's template folders, the naming rules and path limits, the catalogs' form with their declared
owner, keywords and the language selector last, every link, fragment, catalog route and reachability
(``navigation.check``, where a file kept whole answers only for links of it that resolved in the source) and the
skill profile's own rules. An output over the line limit that holds one unit and nothing else, a unit the engine
cannot split, is no finding: its path is listed in the metrics as ``kept_oversized``, so review and the owner see it.

The condition is ``stale`` when an artifact is not current, ``structural_failure`` with any other finding,
``review_required`` when the candidate names review items, and ``verified`` otherwise.
"""

import json
import posixpath
import re
from collections import Counter

from . import catalog, code_syntax, markdown, naming, navigation, render, skill_profile, splitting
from . import proposal as operations
from .contracts import Failure, checked, lf, lines, seal
from .inventory import catalog_file, fresh, source_bytes

WHITESPACE = re.compile(r"\s+")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
PARSERS = ("python", "json", "xml", "yaml", "tomllib")
STALE = ("stale", "source_changed", "artifact")
ROLES = {"entrypoint": "entrypoint", "router": "router", "catalog": "catalog", "selector": "markdown",
         "placeholder": "template"}
# The evidence ID of one review fix: its round and number, as the review fixes record it.
REVIEW_FIX = re.compile(r"x[1-9][0-9]*-[1-9][0-9]*")
CODE_SPAN = re.compile(r"(`+)(.+?)\1", re.DOTALL)
# The blocks a content edit of a review fix never touches: code a model copies and headings links point to.
KEPT_BLOCKS = ("heading", "fence", "code", "front_matter")


def repair_problem(text, repair):
    """Why one layout or label repair breaks its kind's rule on its unit's text, as (code, reason), or None: a layout
    repair changes only whitespace, a label repair only a fence's language, and neither changes the unit's blocks or
    leaves code a parser read refused. ``at`` names the repair's position; any other kind has no rule here."""

    before, after, at = repair["before"], repair["after"], repair["at"]
    if repair["kind"] == "layout" and WHITESPACE.sub("", before) != WHITESPACE.sub("", after):
        return "repair_kind", "changes more than whitespace"
    if repair["kind"] == "label":
        old, new = before.split("\n"), after.split("\n")
        fences = [(FENCE.match(a), FENCE.match(b)) for a, b in zip(old, new) if a != b]
        if len(old) != len(new) or not all(x and y and x.group(1) == y.group(1) for x, y in fences):
            return "repair_kind", "changes more than a fence's language"
    if repair["kind"] not in ("layout", "label"):
        return None
    repaired = text[:at] + after + text[at + len(before):]
    old_blocks, new_blocks = markdown.blocks(text.encode("utf-8")), markdown.blocks(repaired.encode("utf-8"))
    if [block["kind"] for block in old_blocks] != [block["kind"] for block in new_blocks]:
        return "repair_kind", "changes the unit's blocks"
    for first, second in zip(old_blocks, new_blocks):
        if first["kind"] not in ("fence", "code"):
            continue
        classes = []
        for value, block in ((text, first), (repaired, second)):
            raw = value.encode("utf-8")
            code = code_syntax.content(raw[block["start"]:block["end"]], block["kind"] == "fence",
                                       block.get("closed", True))
            classes.append(code_syntax.classify(code, block.get("language", "")))
        if classes[0]["parser"] in PARSERS and classes[0]["class"] != "unparsed" and classes[1]["class"] == "unparsed":
            return "repair_breaks_code", (f"leaves {classes[1]['language']} code its parser refuses: "
                                          f"{classes[1]['detail']}")
    return None


def content_kept(text, at, before, after):
    """Why a content edit of a unit's text, replacing ``before`` at ``at`` with ``after``, leaves prose, or None when
    it keeps to it: the edit touches no code block, heading or front matter, and the unit's text keeps the same
    headings and code blocks, code spans and link destinations, read over the whole text, so an edit of part of a link
    or span is seen."""

    raw = text.encode("utf-8")
    low, high = len(text[:at].encode("utf-8")), len(text[:at + len(before)].encode("utf-8"))
    for block in markdown.blocks(raw):
        if block["kind"] not in KEPT_BLOCKS:
            continue
        end = block["start"] + len(raw[block["start"]:block["end"]].rstrip())
        if low < end and block["start"] < high:
            return f"it touches a {block['kind']} block"
    edited = text[:at] + after + text[at + len(before):]
    kinds = [[block["kind"] for block in markdown.blocks(value.encode("utf-8")) if block["kind"] in KEPT_BLOCKS]
             for value in (text, edited)]
    if kinds[0] != kinds[1]:
        return "it adds or removes a heading or code block"
    spans = [Counter(match.group(0) for match in CODE_SPAN.finditer(value)) for value in (text, edited)]
    if spans[0] != spans[1]:
        return "it changes a code span"
    try:
        routes = [Counter(url for url, _line in navigation.routes(value.encode("utf-8"))) for value in (text, edited)]
    except Failure:
        return "its link destinations cannot be read"
    if routes[0] != routes[1]:
        return "it changes a link destination"
    return None


def _finding(code, path, detail):
    return {"code": code, "path": path, "detail": detail}


def _chain(inventory, proposal, candidate):
    """Findings for artifacts that are not sealed by the running implementation or not bound to each other."""

    found = []
    for value, kind in ((inventory, "inventory"), (proposal, "proposal"), (candidate, "candidate")):
        try:
            checked(value, kind)
        except Failure as exc:
            found.append(_finding("artifact", kind, f"{exc.code}: {exc.detail}"))
    if found:
        return found
    if proposal["inventory_digest"] != inventory["digest"]:
        found.append(_finding("stale", "proposal", "the proposal is of another inventory"))
    if candidate["inventory_digest"] != inventory["digest"] or candidate["proposal_digest"] != proposal["digest"]:
        found.append(_finding("stale", "candidate", "the candidate is of another inventory or proposal"))
    return found


class _Check:
    """One candidate's checks after its artifacts are current."""

    def __init__(self, inventory, proposal, candidate, files):
        self.inventory, self.proposal, self.candidate, self.files = inventory, proposal, candidate, files
        self.found, self.kept = [], []
        self.raws = {source["path"]: source_bytes(source) for source in inventory["sources"]}
        self.sources = {source["path"]: source for source in inventory["sources"]}
        self.units = {unit["id"]: unit for source in inventory["sources"] for unit in source["units"]}
        self.limit = inventory["policy"]["max_lines"]
        self.roots = ["", *(item["path"] for item in proposal["profile"]["product_roots"])]

    def add(self, code, path, detail):
        self.found.append(_finding(code, path, detail))

    def reproduction(self):
        """The candidate and staged files the proposal renders to, compared with the ones handed in."""

        try:
            again, staged = render.build(self.inventory, self.proposal)
        except Failure as exc:
            self.add(exc.code, "candidate", f"the proposal does not render: {exc.detail}")
            return False
        if again != self.candidate:
            self.add("candidate_mismatch", "candidate", "the candidate differs from the proposal's rendering")
        for path in sorted(set(staged) | set(self.files)):
            if path not in self.files:
                self.add("staged_missing", path, "the staged tree lacks this candidate file")
            elif path not in staged:
                self.add("staged_extra", path, "the staged tree holds a file the candidate does not")
            elif self.files[path] != staged[path]:
                self.add("staged_mismatch", path, "the staged bytes differ from the candidate's")
        return True

    def piece_range(self, piece):
        """Whether a piece's source range is what its role says: a unit, a part, a table header or a definition."""

        uid, part, number = render.reference(piece["ref"])
        unit, source = self.units.get(uid), self.sources.get(piece["source"])
        if unit is None or source is None or not any(item["id"] == uid for item in source["units"]):
            return False
        span = (piece["start"], piece["end"])
        if piece["role"] == "unit":
            return part is None and number is None and span == (unit["start"], unit["end"])
        if piece["role"] == "part":
            return part is not None and part <= len(unit["parts"]) and span == (
                unit["parts"][part - 1]["start"], unit["parts"][part - 1]["end"])
        if piece["role"] == "restructure":
            return number is not None and span == (unit["start"], unit["end"])
        if piece["role"] == "header":
            last = source["blocks"][unit["blocks"][-1]]
            return last["kind"] == "table" and span == (last["header"][0], last["delimiter"][1])
        if piece["role"] == "definition":
            return any(span == (item["start"], item["end"]) and unit["start"] <= item["start"] < unit["end"]
                       for block in source["blocks"] if block["kind"] == "definitions"
                       for item in block["definitions"])
        return False

    def edit(self, uid, base, item):
        """Whether one recorded edit is a declared removal or repair of this unit, applied to its exact text."""

        start, end, replacement, (kind, index) = item
        if kind == "removals" and 0 <= index < len(self.proposal["removals"]):
            removal = self.proposal["removals"][index]
            return (removal["unit"] == uid and replacement == ""
                    and base[start:end].startswith(removal["line"].rstrip(" \t")))
        if kind == "repairs" and 0 <= index < len(self.proposal["repairs"]):
            repair = self.proposal["repairs"][index]
            return repair["unit"] == uid and base[start:end] == repair["before"] and replacement == repair["after"]
        return False

    def accounting(self, record):
        """A Markdown output rebuilt from its recorded pieces alone, compared with its staged bytes."""

        path, value = record["path"], ""
        parts = {item["unit"]: item["parts"] for item in self.proposal["repairs"] if item["kind"] == "restructure"}
        for piece in record["segments"]:
            if piece["role"] == "separator":
                if piece["text"] not in ("\n", "\n\n"):
                    self.add("accounting", path, "a separator holds more than line endings")
                    return
                value += piece["text"]
                continue
            if not self.piece_range(piece):
                self.add("accounting", path, f"{piece['role']} {piece['ref']} names no such source range")
                return
            uid, _part, number = render.reference(piece["ref"])
            if piece["role"] == "restructure":
                if uid not in parts or number is None or number > len(parts[uid]):
                    self.add("accounting", path, f"{piece['ref']} names no declared restructure part")
                    return
                base = render.restructured(parts[uid][number - 1])
            else:
                base = lf(self.raws[piece["source"]][piece["start"]:piece["end"]]).decode("utf-8")
            if piece["edits"] and piece["role"] not in ("unit", "part", "header"):
                self.add("accounting", path, f"{piece['role']} {piece['ref']} carries edits")
                return
            for item in piece["edits"]:
                if not self.edit(uid, base, item):
                    self.add("accounting", path, f"an edit of {uid} is no declared removal or repair of its text")
                    return
            text = render.apply(base, piece["edits"])
            for start, end, old, new in reversed(piece["rewrites"]):
                if text[start:end] != old or old == new:
                    self.add("accounting", path, f"a link rewrite of {piece['ref']} does not replace {old!r}")
                    return
                text = text[:start] + new + text[end:]
            value += text
        if render.finish(value).encode("utf-8") != self.files.get(path):
            self.add("accounting", path, "the output differs from its pieces rebuilt from the source")

    def coverage(self):
        retired = set()
        for item in self.proposal["retirements"]:
            target = item["target"]
            retired.update([unit["id"] for unit in self.sources[target]["units"]] if target in self.sources
                           else [target])
        outputs = {record["path"] for record in self.candidate["outputs"]}
        for path, units in self.candidate["file_map"].items():
            for uid, homes in units.items():
                if (uid in retired) == bool(homes) or not set(homes) <= outputs:
                    self.add("coverage", path, f"{uid} is placed {len(homes)} times, retired: {uid in retired}")

    def repairs(self):
        """The kind rules: layout changes only whitespace, label only a fence's language, and neither changes a
        unit's blocks or breaks code a parser read; a content repair a review fix made keeps to prose; and a
        restructure's parts are the engine's split of its unit after the unit's other edits."""

        owner = {unit["id"]: source["path"] for source in self.inventory["sources"] for unit in source["units"]}
        changes = None
        for repair in self.proposal["repairs"]:
            uid = repair["unit"]
            path = owner[uid]
            text = operations.unit_text(self.raws[path], self.units[uid])
            if repair["kind"] == "restructure":
                if changes is None:
                    changes = operations.edits(self.inventory, self.proposal)[0]
                folded = render.apply(text, changes.get(uid, []))
                if splitting.parts(folded, self.limit) != repair["parts"]:
                    self.add("restructure_split", path, f"the parts of {uid} are not the engine's split of its text")
                continue
            before, after = repair["before"], repair["after"]
            at = repair["at"] if repair["at"] is not None else text.find(before)
            if repair["kind"] == "content":
                if any(REVIEW_FIX.fullmatch(key) for key in repair["evidence"]):
                    reason = content_kept(text, at, before, after)
                    if reason is not None:
                        self.add("repair_kind", path, f"a review fix's content repair of {uid} leaves prose: {reason}")
                continue
            problem = repair_problem(text, dict(repair, at=at))
            if problem is not None:
                self.add(problem[0], path, f"a {repair['kind']} repair of {uid} {problem[1]}")

    def outputs(self):
        longest = ("", 0)
        for record in self.candidate["outputs"]:
            path, raw = record["path"], self.files.get(record["path"], b"")
            if posixpath.basename(path) == skill_profile.data()["templates"]["placeholder"] and not any(
                    posixpath.dirname(path) == (f"{root}/{folder}" if root else folder)
                    for root in self.roots for folder in skill_profile.template_folders()):
                self.add("template_folder", path, "a placeholder sits outside a skill root's template folder")
            if record["role"] == "file":
                continue
            try:
                value = raw.decode("utf-8")
            except UnicodeDecodeError:
                self.add("encoding", path, "the output is not UTF-8")
                continue
            if raw.startswith(b"\xef\xbb\xbf"):
                self.add("encoding", path, "the output starts with a byte order mark")
            if b"\r" in raw:
                self.add("newline", path, "the output holds a carriage return")
            count = lines(raw)
            longest = max(longest, (path, count), key=lambda item: item[1])
            if count > self.limit and self.unsplit(record):
                self.kept.append(path)
            elif count > self.limit:
                self.add("line_limit", path, f"{count} lines, the limit is {self.limit}")
            if record["role"] == "markdown":
                self.reference(record, value)
            if catalog_file(posixpath.basename(path)):
                self.catalog(path, raw)
        return longest

    def unsplit(self, record):
        """Whether a Markdown output holds one whole unit and nothing else that the engine cannot split, so its line
        count is the unit's own."""

        held = [piece for piece in record["segments"] if piece["role"] in render.PLACED]
        if record["role"] != "markdown" or len(held) != 1 or held[0]["role"] != "unit":
            return False
        if any(piece["role"] == "definition" for piece in record["segments"]):
            return False
        piece = held[0]
        unit = self.units[render.reference(piece["ref"])[0]]
        text = render.apply(lf(self.raws[piece["source"]][piece["start"]:piece["end"]]).decode("utf-8"),
                            piece["edits"])
        return not unit["parts"] and splitting.parts(text, self.limit) is None

    def reference(self, record, value):
        """A Markdown output's content: something besides headings, and no fence left open that its source closed."""

        path = record["path"]
        if not value.strip():
            self.add("empty_output", path, "the output holds nothing")
            return
        blocks = markdown.blocks(value.encode("utf-8"))
        if all(block["kind"] in ("heading", "blank") for block in blocks):
            self.add("heading_only", path, "the output holds headings and nothing else")
        held = any(not item["closed"] for piece in record["segments"] if piece["role"] in ("unit", "part")
                   for item in self.units[render.reference(piece["ref"])[0]]["code"])
        if not held and any(block["kind"] == "fence" and not block["closed"] for block in blocks):
            self.add("unclosed_fence", path, "a fence the source closed stays open")

    def catalog(self, path, raw):
        """A catalog's form, as the owner's skill-drafting verifier reads it: the owner it declares, ``.`` for the
        main root's catalog, a product root's path or a focused catalog's area; each record a topic, a file and an
        "Open when" summary, all text, and a list of keyword strings; the language selector last, named from the
        catalog's owner, ``references/languages.md`` from a skill root and ``languages.md`` from an area."""

        try:
            records = catalog.parse(raw, path)
        except Failure as exc:
            self.add("catalog_form", path, str(exc.detail))
            return
        if json.loads(raw.decode("utf-8")).get("owner") != catalog.declared(path):
            self.add("catalog_form", path, f"the catalog declares its owner, {catalog.declared(path)}")
        language = skill_profile.data()["language"]
        start = skill_profile.data()["summary"]["start"]
        last = language["selector"] if posixpath.basename(posixpath.dirname(path)) == "references" else (
            skill_profile.selector_name())
        shaped = all(set(item) == {"topic", "file", "summary", "keywords"}
                     and all(isinstance(item[key], str) and item[key].strip() for key in ("topic", "file", "summary"))
                     and item["summary"].startswith(start) and isinstance(item["keywords"], list)
                     and all(isinstance(word, str) and word.strip() for word in item["keywords"]) for item in records)
        if not records or not shaped or records[-1]["file"] != last or records[-1]["topic"] != language["topic"]:
            self.add("catalog_form", path, "records hold a topic, a file, an \"Open when\" summary and keywords, the "
                     f"language selector last as {last}")

    def naming(self):
        roles = {source["path"]: source["role"] for source in self.inventory["sources"]}
        entries = []
        for record in self.candidate["outputs"]:
            if record["role"] == "generated":
                entries.append((record["path"], ROLES.get(record["kind"], "markdown")))
            elif record["role"] == "file":
                entries.append((record["path"], roles[record["source"]]))
            else:
                entries.append((record["path"], "markdown"))
        topics = [(item["path"], item["topic"]) for item in self.proposal["areas"]]
        topics += [(item["path"], item["topic"]) for item in self.proposal["profile"]["product_roots"]]
        # A skill that declares product roots is nested and may hold deeper paths.
        nested = bool(self.proposal["profile"]["product_roots"])
        for item in naming.findings(entries, topics, nested):
            self.add(item["code"], item["path"], item["detail"])

    def run(self):
        if not self.reproduction():
            return {}
        for record in self.candidate["outputs"]:
            if record["role"] == "markdown":
                self.accounting(record)
        self.coverage()
        self.repairs()
        longest = self.outputs()
        self.naming()
        kept = {record["path"]: record["source"] for record in self.candidate["outputs"] if record["role"] == "file"}
        links, counts = navigation.check(self.files, self.roots, kept, self.raws)
        self.found += links
        self.found += skill_profile.findings(self.inventory, self.proposal, self.files)
        changes = {}
        for record in self.candidate["outputs"]:
            for name in record["changes"]:
                changes[name] = changes.get(name, 0) + 1
        return {"files": len(self.candidate["outputs"]), "limit": self.limit,
                "longest": {"path": longest[0], "lines": longest[1]}, "kept_oversized": sorted(self.kept),
                "changes": dict(sorted(changes.items())),
                **counts}


def verify(inventory, proposal, candidate, files, *, live=True):
    """The sealed verification of a staged candidate: ``files`` maps every staged path to its bytes."""

    found, metrics = _chain(inventory, proposal, candidate), {}
    if not found and live:
        found += [_finding("source_changed", path, "the live source no longer matches the inventory")
                  for path in fresh(inventory)]
    if not found:
        check = _Check(inventory, proposal, candidate, files)
        metrics = check.run()
        found = check.found
    found = sorted(found, key=lambda item: (item["path"], item["code"], item["detail"]))
    condition = ("stale" if any(item["code"] in STALE for item in found) else "structural_failure" if found
                 else "review_required" if candidate.get("required_reviews") else "verified")
    return seal("verification", inventory_digest=inventory.get("digest"), proposal_digest=proposal.get("digest"),
                candidate_digest=candidate.get("digest"), condition=condition, findings=found, metrics=metrics,
                required_reviews=candidate.get("required_reviews", []) if condition != "stale" else [])
