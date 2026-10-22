"""Source defects: damage a source already holds, reported so that a declared repair can fix it.

Conformance keeps source bytes, so it would also keep damage the source already holds. These checks find it; nothing
here changes a byte. Each finding names its file, the byte offset of the block or range it sits in, its 1-based line,
a code and the detail, and the conformance steps turn findings into repair tasks whose repairs review sees:

- ``flattened_code``: in C-family code or code with no language, a long line holding several statements, or a ``//``
  comment followed by code: a signature opening its body, a qualifier such as ``__DEVICE__``, a return or a typed
  declaration after a semicolon, a declaration joined to the comment's last word, such as ``registeredconst x =``,
  a declaration or a string followed by a comma or a colon two or more spaces after the comment's text, the
  indentation a lost line break left, or a braced statement;
- ``lost_indentation``: Python whose block opener is followed by a statement no deeper than the opener, rather than
  by a comment standing in for a body, or YAML whose empty keys sit above sibling keys, the trace flattening leaves;
- ``digit_member``: inside code, after a parenthesis or an arithmetic operator, a one-letter name followed by a dot and
  digits, such as ``(y.5)`` for ``(y-.5)``, while names such as ``h.264`` and ``X.509`` stay;
- ``split_identifier``: inside code, an identifier split by a space beside an underscore, such as ``p_ Width``,
  ``p _B`` or ``__ TEXTURE__``;
- ``missing_language``, ``unclosed_fence`` and ``malformed_fence``: a fence with no language, a fence that never
  closes, and a fence line the parser read as paragraph text;
- ``refused_code``: a code block its language's parser refuses, with the parser and its message, such as Rust holding
  a glyph an export left in it, when no ``lost_indentation``, ``flattened_code``, ``split_identifier`` or
  ``digit_member`` finding already names what the parser refuses;
- ``code_in_prose``: code merged into prose, a paragraph line the Reprose parser leaves with no prose that shows code
  syntax or a sentence's line holding a statement (ranges from ``reprose.py``);
- ``heading_run``: three or more headings of one level with nothing between them, which read like table cells or
  diagram labels;
- ``detached_heading``: a file that ends in a heading with nothing after it;
- ``table_cells``: a table row whose cell count differs from its header's;
- ``html_table_code``: an HTML table holding code;
- ``broken_link``: a local link, image or reference definition that the source tree does not resolve, since it names
  no file, no anchor of its Markdown target, an absolute path or a path outside the skill (``navigation.broken``);
- ``retrieval_artifact``: a retrieval corpus, such as JSON Lines, inside a ``references`` tree, the main root's or a
  separate product root's.

Code inside code blocks and code spans is read with its string literals blanked, and a code block's comments too
where its language marks them, so a URL or a comment's prose is never mistaken for code. Code merged into prose is read
the same way with its code spans, links, tags, URLs and underscore emphasis set aside, so a code span's identifier is
found once and an emphasized word's closing underscore is never read as a split identifier.

The language families, the code patterns, the elisions and the thresholds are the content templates'
(``common/code_defects.toml``); the Markdown and HTML forms stay here.
"""

import bisect
import re

from . import templates
from .markdown import physical_lines
from .reprose import MARKUP

# The code findings that name what makes a parser refuse a block, so the block takes no refused_code beside them.
EXPLAINED = ("lost_indentation", "flattened_code", "split_identifier", "digit_member")
SPAN = re.compile(r"(`+)(.+?)\1", re.DOTALL)
FENCE_TEXT = re.compile(r" {0,3}(?:`{3,}|~{3,})")
HTML_TABLE = re.compile(r"<table\b", re.IGNORECASE)
HTML_CODE = re.compile(r"<(?:code|pre)\b", re.IGNORECASE)
# Underscore emphasis around one or more words, which code merged into prose may keep from its sentence.
EMPHASIS = re.compile(r"(?<!\w)_([A-Za-z][A-Za-z ]*)_(?!\w)")


def _finding(code, path, offset, line, detail):
    return {"code": code, "path": path, "offset": offset, "line": line, "detail": detail}


def _line(offsets, offset):
    """The 1-based line holding a byte offset."""

    return max(1, bisect.bisect_right(offsets, offset))


def _inside_code(path, offset, line, text, language=None):
    """Digit members and split identifiers in one line of a code block or one code span."""

    plain = templates.pattern("common.code_defects.string_literal").sub('""', text)
    if language in templates.word_set("common.code_defects.c_family"):
        plain = templates.pattern("common.code_defects.slash_comment").sub("", plain)
    elif language in templates.word_set("common.code_defects.hash_comment_languages"):
        plain = templates.pattern("common.code_defects.hash_comment").sub("", plain)
    found = [_finding("digit_member", path, offset, line, match.group(0))
             for match in templates.pattern("common.code_defects.digit_member").finditer(plain)]
    return found + [_finding("split_identifier", path, offset, line, match.group(0))
                    for match in templates.pattern("common.code_defects.split_identifier").finditer(plain)]


def _depth(line):
    return len(line) - len(line.lstrip())


def _python_flattened(item):
    """Refused Python whose block opener is followed by a statement no deeper than the opener. A comment indented
    under the opener stands in for a body, and a session's line numbers are not its content's."""

    match = templates.pattern("common.code_defects.python_indented_body").match(item["detail"])
    lines = item["content"].split("\n")
    if item["class"] != "unparsed" or not match or any(line.startswith(">>>") for line in lines):
        return False
    body, opener = int(match.group(1)) - 1, int(match.group(2)) - 1
    if not 0 <= opener < body < len(lines):
        return False
    if any(line.lstrip().startswith("#") and _depth(line) > _depth(lines[opener]) for line in lines[opener + 1:body]):
        return False
    text = lines[body]
    statement = text.strip() and not text.lstrip().startswith("#") and text.strip() not in templates.word_set(
        "common.code_defects.elisions")
    return bool(statement) and _depth(text) <= _depth(lines[opener])


def _yaml_flattened(content):
    """YAML whose nesting was flattened: two or more keys with nothing after their colon, each followed by another key
    no deeper than itself. Parsing cannot see this, since the flattened text is valid YAML. A comment indented under
    a key stands in for its value."""

    lines = [line for line in content.split("\n") if line.strip()]
    empty, key = (templates.pattern("common.code_defects.yaml_empty_key"),
                  templates.pattern("common.code_defects.yaml_key"))
    pairs = sum(1 for line, following in zip(lines, lines[1:])
                if empty.fullmatch(line) and key.match(following) and _depth(following) <= _depth(line))
    return pairs >= templates.number("common.code_defects.flattened_yaml_pairs")


def _code_block(path, item, first_line):
    """Findings in one code block: its label, its closure, its class and each of its lines."""

    found, start, name = [], item["start"], item["language_name"]
    if item["fenced"] and not item["label"].strip():
        found.append(_finding("missing_language", path, start, first_line, "a fence with no language"))
    if item["fenced"] and not item["closed"]:
        found.append(_finding("unclosed_fence", path, start, first_line, "the fence never closes"))
    if name == "python" and _python_flattened(item):
        found.append(_finding("lost_indentation", path, start, first_line, item["detail"]))
    if name == "yaml" and _yaml_flattened(item["content"]):
        found.append(_finding("lost_indentation", path, start, first_line, "keys with no value above sibling keys"))
    content_line = first_line + (1 if item["fenced"] else 0)
    for number, text in enumerate(item["content"].split("\n")):
        line = content_line + number
        # Code with no language is read as C-family code, so flattening is found beside its missing language.
        if name in templates.word_set("common.code_defects.c_family") or not name:
            plain = text
            for key, replacement in templates.mapping("common.code_defects.blanked").items():
                plain = templates.pattern(key).sub(replacement, plain)
            if len(text) > templates.number("common.code_defects.long_line") and plain.count(";") >= templates.number(
                    "common.code_defects.long_line_statements"):
                found.append(_finding("flattened_code", path, start, line, "several statements on one line"))
            elif templates.pattern("common.code_defects.comment_code").search(plain):
                found.append(_finding("flattened_code", path, start, line, "code after a // comment"))
        found += _inside_code(path, start, line, text, name)
    # A finding that names what makes the parser refuse the block answers for its refusal too.
    if item["class"] == "unparsed" and item["parser"] and not any(finding["code"] in EXPLAINED for finding in found):
        found.append(_finding("refused_code", path, start, first_line, f"{item['parser']}: {item['detail']}"))
    return found


def explains(item):
    """Whether one code block's own findings name what makes its parser refuse it, for a code item as ``markdown``
    takes it."""

    return any(finding["code"] in EXPLAINED for finding in _code_block("", item, 1))


def _cells(row):
    """The cells of one table row: pipes split them, except escaped pipes and pipes inside code spans."""

    text = row.strip()
    text = text[1:] if text.startswith("|") else text
    text = text[:-1] if text.endswith("|") and not text.endswith("\\|") else text
    masked = SPAN.sub(lambda match: "x" * len(match.group(0)), text.replace("\\|", "xx"))
    return masked.count("|") + 1


def _block(path, raw, block, offsets, contents):
    """Findings in one block's text: fence lines read as text, code spans, table rows and HTML tables."""

    found, kind = [], block["kind"]
    if kind == "paragraph":
        last = bisect.bisect_left(offsets, block["end"])
        for index in range(block["line"], last):
            if FENCE_TEXT.match(contents[index]):
                found.append(_finding("malformed_fence", path, block["start"], index + 1, "a fence line read as text"))
    if kind in ("paragraph", "list", "table", "blockquote", "heading"):
        body = raw[block["start"]:block["end"]].decode("utf-8")
        for match in SPAN.finditer(body):
            offset = block["start"] + len(body[:match.start()].encode("utf-8"))
            found += _inside_code(path, block["start"], _line(offsets, offset), match.group(2))
    if kind == "table":
        width = _cells(contents[block["line"]])
        for start, _end in block["rows"]:
            index = _line(offsets, start) - 1
            count = _cells(contents[index])
            if count != width:
                found.append(_finding("table_cells", path, start, index + 1, f"{count} cells under {width} headers"))
    if kind == "html":
        body = raw[block["start"]:block["end"]].decode("utf-8")
        if HTML_TABLE.search(body) and HTML_CODE.search(body):
            found.append(_finding("html_table_code", path, block["start"], block["line"] + 1,
                                  "an HTML table holds code"))
    return found


def _headings(path, blocks):
    """Runs of same-level headings with nothing between them, and a file ending in a heading."""

    found, run = [], []
    for block in [*blocks, None]:
        if block is not None and block["kind"] == "heading" and (not run or block["level"] == run[-1]["level"]):
            run.append(block)
            continue
        if len(run) >= templates.number("common.code_defects.heading_run"):
            found.append(_finding("heading_run", path, run[0]["start"], run[0]["line"] + 1,
                                  f"{len(run)} headings with nothing between them"))
        run = [block] if block is not None and block["kind"] == "heading" else []
    if blocks and blocks[-1]["kind"] == "heading":
        found.append(_finding("detached_heading", path, blocks[-1]["start"], blocks[-1]["line"] + 1,
                              "the file ends in a heading"))
    return found


def markdown(path, raw, blocks, code, prose_code=()):
    """The defects of one Markdown file, from its blocks, its code blocks and the code ranges the Reprose parser finds
    in its prose. Each code item holds a code block's ``start``, ``fenced``, ``closed`` and ``label`` from its unit
    with its ``content`` and its classification as ``language_name``, ``class`` and ``detail``."""

    offsets, contents = physical_lines(raw)
    lines = {block["start"]: block["line"] + 1 for block in blocks}
    found = []
    for item in code:
        found += _code_block(path, item, lines[item["start"]])
    for block in blocks:
        found += _block(path, raw, block, offsets, contents)
    found += _headings(path, blocks)
    for start, end in prose_code:
        line = _line(offsets, start)
        text = raw[start:end].decode("utf-8", "replace")
        found.append(_finding("code_in_prose", path, start, line, text[:80]))
        found += _inside_code(path, start, line, EMPHASIS.sub(r" \1 ", MARKUP.sub(" ", text)))
    return sorted(found, key=lambda item: (item["line"], item["offset"], item["code"], item["detail"]))


def links(path, raw, broken):
    """A ``broken_link`` for each local link of one Markdown file that its source tree does not resolve: ``broken``
    holds each one's 0-based line and reason, as ``navigation.broken`` gives them."""

    offsets, _contents = physical_lines(raw)
    return [_finding("broken_link", path, offsets[line], line + 1, reason) for line, reason in broken]


def artifact(path, role):
    """A retrieval corpus inside a reference tree."""

    if role == "artifact" and "references" in path.split("/")[:-1]:
        return [_finding("retrieval_artifact", path, 0, 1, "a retrieval corpus in the reference tree")]
    return []
