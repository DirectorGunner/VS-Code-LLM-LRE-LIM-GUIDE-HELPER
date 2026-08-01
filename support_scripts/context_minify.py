"""Minify HTML or Markdown into a single-line markdown file for AI model context windows.

WHY THIS EXISTS
    Web minifiers shrink HTML/CSS/JS for browsers; this tool does the same job for AI model
    context. Documents written for humans carry structure and decoration (tag scaffolding,
    stylesheets, headings markup, list bullets, blank lines) that a language model does not
    need in order to understand the content. Stripping it mechanically shrinks the tokens a
    model pays to load the document, without changing what the document says.

WHAT IT DOES (mechanical tier only)
    Input:  one HTML file or one Markdown file.
    Output: one markdown file whose prose is a single line of plain text. A markdown fenced
    code block is the one thing that keeps its own lines - see MARKDOWN CODE IS VERBATIM.
    Every transform is deterministic (same input always gives the same output, byte for byte,
    under any hash seed or process), needs no per-document flags, and uses only the Python
    standard library. The tool never rewrites prose, never summarizes, and never drops
    sentence content on its own - judgment-tier compression (rewriting wordy prose) is
    deliberately out of scope and stays with a human or an agent. Running the tool on its own
    output is a no-op: minifying twice equals minifying once.

HOW STRUCTURE BECOMES TEXT
    Headings            "<h2>Rules</h2>" / "## Rules"      ->  "Rules: "
    Table cells         one row's cells                    ->  "cell | cell | cell ;"
    Bullet items        "<li>x</li>" / "- x"               ->  "x ;"
    Ordered items       "1. x"                             ->  "1. x"   (the number is
                        content and already separates the items, so it is left alone)
    Definition lists    "<dt>t</dt><dd>d</dd>"             ->  "t = d ;"
    HTML <pre>          escaped source such as "&lt;div&gt;" -> "`<div>`"  (entities decoded,
                        inner whitespace collapsed, wrapped in backticks so a model can tell
                        it is verbatim code, shielded from every other transform)
    Inline `code`       kept, in a backtick run long enough to hold its own backticks
    Links, same page    '<a href="#x">text</a>' / [text](#x) -> "text"      (anchor dropped)
    Links, external     '<a href="https://u">text</a>'       -> "text (https://u)"
    Emphasis            **bold**, __bold__, *italic*, _italic_, ~~strike~~ -> the words alone
    Whitespace          every run of spaces/newlines       ->  one space

MARKDOWN CODE IS VERBATIM
    Whitespace inside a fenced code block is semantic: Python indentation, YAML nesting and
    shell heredocs stop working if it is collapsed. So a ``` or ~~~ block is carried through
    byte for byte - info string, indentation, blank lines and all - on its own lines, exactly
    as a JavaScript minifier leaves the inside of a string literal alone. Fences are found by
    scanning lines, so three backticks quoted inside a sentence open nothing, a fence is
    closed only by the same character at the same length or longer, and nested fences survive.
    A markdown document with no fenced code still minifies to a single line.

WHAT IS DROPPED
    Always (universally safe, carries no content): HTML comments, and in HTML input also
    <style>, <script>, <template> and <head>.
    Only when explicitly requested with --drop (document-specific presentational or
    duplicative regions): elements matching "#some-id", ".some-class", or a bare tag name
    such as "nav" or "footer". Dropping removes the element and everything inside it.
    --drop applies to HTML input only; markdown needs no per-document configuration.

SELF-VERIFICATION (fails closed)
    --require-pattern REGEX declares tokens that MUST survive minification, for example
    rule ids like "(?:ARC|UIX)-\\d{3}". After minifying, the tool collects every regex match
    from the SOURCE text and checks each one also appears in the OUTPUT text. If anything
    would be lost, the tool refuses to write the output file and exits with code 2. This is
    a generator, so it fails closed - unlike an advisory checker, there is nothing for a
    human to triage when the tool can simply refuse to emit a lossy file.

USAGE
    python support_scripts/context_minify.py <input> [--out PATH] [--mirror-out PATH]...
        [--format auto|html|md] [--drop SELECTOR]... [--require-pattern REGEX]...
        [--keep-lines] [--json]

    The output is pure content, always: no headers, no provenance lines. The _minified
    filename suffix already identifies the source sibling.

    Example (writes both byte-identical root agent instruction files in one invocation):
    python support_scripts/context_minify.py AGENTS_unminified.md --out AGENTS.md
        --mirror-out CLAUDE.md

    Example (regenerates this repo's architecture contract twin):
    python support_scripts/context_minify.py docs/ARCHITECTURE_main.html --drop nav --drop .hero
        --drop "#checklist" --drop .demo-history --drop footer
        --require-pattern "(?:ARC|UIX)-\\d{3}" --header "..."

    Exit codes: 0 = output written and verified; 2 = a --require-pattern match would be
    lost (nothing written); other nonzero = usage or I/O error.
"""

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

# HTML "void" elements: tags that never have a closing tag (<br>, <img>, ...). The subtree
# skipper must know these, because a void tag inside a skipped region will never produce an
# end-tag event, so it must not change the skip depth counter.
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr"}

# Tags whose entire subtree is ALWAYS dropped: they carry rendering/behavior, not content.
SKIP = {"style", "script", "template", "head"}

# Block-level containers. When one of these closes we emit a line break token ("\n") so that
# separate blocks cannot run together into one word; the final flatten pass turns those
# breaks into single spaces (default) or real lines (--keep-lines).
BLOCK_END = {"p", "div", "section", "article", "ul", "ol", "table", "header", "footer",
             "blockquote", "dl", "main", "aside", "figure"}

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def parse_selector(sel):
    """Turn one --drop argument into a (kind, value) pair the HTML walker can match.

    "#foo"  -> ("id", "foo")      matches an element with id="foo"
    ".bar"  -> ("class", "bar")   matches an element whose class attribute contains "bar"
    "nav"   -> ("tag", "nav")     matches every <nav> element
    """
    if sel.startswith("#"):
        return ("id", sel[1:])
    if sel.startswith("."):
        return ("class", sel[1:])
    return ("tag", sel.lower())


class _HtmlMin(HTMLParser):
    """Streaming HTML-to-text converter built on the stdlib event-based HTMLParser.

    HTMLParser walks the document once and fires a method per event: handle_starttag for
    every "<tag ...>", handle_endtag for every "</tag>", handle_data for the text between
    tags. This class reacts to those events by appending small text tokens to self.toks;
    joining self.toks at the end yields the flattened document.

    State variables (why each exists):
      skip_depth  How many unclosed tags deep we are inside a dropped subtree. 0 means "not
                  skipping". When a start tag matches SKIP or a --drop selector we set it to
                  1; every nested start tag increments it and every end tag decrements it,
                  so we know exactly when the dropped subtree is over. While it is nonzero,
                  every event is swallowed.
      pre_depth   Nonzero while inside <pre>. Text is then collected raw into prebuf instead
                  of toks, so code keeps its exact characters (entities already decoded by
                  the parser) and is later emitted as one backtick-wrapped span.
      prebuf      The raw text pieces collected inside the current <pre> block.
      headbuf     None normally. Inside <h1>..<h6> it becomes a list collecting the heading
                  text (which may arrive in several handle_data calls when the heading
                  contains inline tags like <em>); on the closing tag the collected text is
                  emitted as "Heading text: ".
      row_first   A stack with one boolean per currently-open <tr>: True until the row's
                  first cell has been emitted. Used to place " | " BETWEEN cells only
                  (a separator before every cell except the first). A stack, not a flag,
                  so nested tables cannot corrupt the state.
      hrefs       A stack of href values for currently-open <a> tags. On </a>, an external
                  (http/https) href is appended as " (url)"; fragment links ("#...") are
                  dropped so only their text remains.

    convert_charrefs=True makes the parser decode entities ("&amp;" -> "&") inside
    handle_data automatically, which is exactly the unescaping the output needs.
    """

    def __init__(self, drops):
        super().__init__(convert_charrefs=True)
        self.drops = drops          # list of (kind, value) selector pairs from parse_selector
        self.toks = []              # output text tokens, joined at the end
        self.skip_depth = 0
        self.pre_depth = 0
        self.prebuf = []
        self.headbuf = None
        self.row_first = []
        self.hrefs = []

    def _dropped(self, tag, attrs):
        """True when this element (and its whole subtree) must be excluded from output."""
        if tag in SKIP:
            return True
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        for kind, val in self.drops:
            if (kind == "tag" and tag == val) or (kind == "id" and a.get("id") == val) \
                    or (kind == "class" and val in classes):
                return True
        return False

    def handle_starttag(self, tag, attrs):
        """React to an opening tag: manage skipping, then emit/prepare structure tokens."""
        if self.skip_depth:
            # Already inside a dropped subtree: just track nesting so we know when it ends.
            # Void tags never get an end tag, so they must not deepen the counter.
            if tag not in VOID:
                self.skip_depth += 1
            return
        if self._dropped(tag, attrs):
            # Start skipping this subtree. A void tag has no subtree - nothing to track.
            if tag not in VOID:
                self.skip_depth = 1
            return
        if tag == "pre":
            self.pre_depth += 1     # enter code-shielding mode
            return
        if self.pre_depth:
            return                  # tags inside <pre> (like <code>) are formatting; ignore
        if tag in HEADINGS:
            self.headbuf = []       # start collecting heading text
        elif tag == "tr":
            self.row_first.append(True)     # new row: next cell is the first one
        elif tag in ("td", "th"):
            # Emit the cell separator before every cell except the row's first.
            if self.row_first and not self.row_first[-1]:
                self.toks.append(" | ")
            if self.row_first:
                self.row_first[-1] = False
        elif tag == "a":
            self.hrefs.append(dict(attrs).get("href") or "")
        elif tag == "br":
            self.toks.append(" ")   # line break inside a block -> just a space

    def handle_startendtag(self, tag, attrs):
        """XHTML-style self-closing tags ("<br/>") behave exactly like start tags here."""
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        """React to a closing tag: finish skipping/shielding/buffering, emit separators."""
        if self.skip_depth:
            if tag not in VOID:
                self.skip_depth -= 1    # reaches 0 when the dropped subtree closes
            return
        if tag == "pre":
            # Leave code-shielding mode: emit the collected code as one backtick span with
            # its internal whitespace collapsed (a newline inside code becomes a space).
            self.pre_depth -= 1
            code = re.sub(r"\s+", " ", "".join(self.prebuf)).strip()
            self.prebuf = []
            if code:
                self.toks.append(" `%s` " % code)
            self.toks.append("\n")
            return
        if self.pre_depth:
            return
        if tag in HEADINGS:
            # Heading finished: emit it as an inline label on its own block.
            text = re.sub(r"\s+", " ", "".join(self.headbuf or [])).strip()
            self.headbuf = None
            if text:
                self.toks.append("\n%s: " % text)
        elif tag == "tr":
            if self.row_first:
                self.row_first.pop()
            self.toks.append(" ;\n")        # row terminator
        elif tag in ("li", "dd"):
            self.toks.append(" ;")          # list item / definition terminator
        elif tag == "dt":
            self.toks.append(" = ")         # "term = definition ;"
        elif tag == "a":
            href = self.hrefs.pop() if self.hrefs else ""
            if href.startswith("http"):
                self.toks.append(" (%s)" % href)    # keep external URLs, drop fragments
        elif tag in BLOCK_END:
            self.toks.append("\n")          # block boundary, becomes a space by default

    def handle_data(self, data):
        """Route text to the right destination based on the current mode."""
        if self.skip_depth:
            return                          # text inside a dropped subtree is discarded
        if self.pre_depth:
            self.prebuf.append(data)        # code text: keep raw for the backtick span
        elif self.headbuf is not None:
            self.headbuf.append(data)       # heading text: buffer until the heading closes
        else:
            self.toks.append(data)          # ordinary content text


def _flatten(text, keep_lines):
    """Collapse whitespace into the final output shape.

    Default: the whole document becomes ONE line (every whitespace run -> one space).
    --keep-lines: each block token line survives as its own line, empties removed.
    Either way, accidental runs of consecutive separators ("; ; ;") collapse to one ";",
    which happens when empty elements produced separators with no content between them.
    """
    if keep_lines:
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
        out = "\n".join(ln for ln in lines if ln)
    else:
        out = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s*;(\s*;)+", " ;", out)


def minify_html(text, drops=(), keep_lines=False):
    """Minify an HTML document string; returns the flattened text (no header line).

    drops: iterable of selector strings ("#id", ".class", "tag") whose elements are
    excluded entirely. See _HtmlMin for the mechanics.
    """
    p = _HtmlMin([parse_selector(s) for s in drops])
    p.feed(text)
    p.close()
    return _flatten("".join(p.toks), keep_lines)


# A fenced code block opens on a line whose first non-blank characters are a run of three or
# more backticks or tildes; everything after the run on that line is the info string.
FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")

# One inline code span: an opening run of N backticks closed by the NEXT run of exactly N.
# "(?!\n[ \t]*\n)" keeps a span inside one paragraph, matching CommonMark's block scoping, so
# an unpaired backtick cannot swallow the rest of the document.
CODE_SPAN = re.compile(r"(?<!`)(`+)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.S)

# Emphasis with a single delimiter. Deliberately NARROWER than CommonMark so it can only
# under-apply (leaving a marker) and never over-apply (eating a character that is not one):
# the run may not touch whitespace on the inside, may not be doubled, and for "_" may not sit
# inside a word - which is what keeps run_tests.py and Kaizen_System_minified.md intact.
EM_STAR = re.compile(r"(?<!\*)\*(?!\s)([^*\n]*[^\s*])\*(?!\*)")
EM_UNDERSCORE = re.compile(r"(?<!\w)_(?!\s)([^_\n]*[^\s_])_(?!\w)")


def _strip_indent(line, width):
    """Remove up to `width` leading blank characters, the way a fence dedents its body."""
    cut = 0
    while cut < width and cut < len(line) and line[cut] in " \t":
        cut += 1
    return line[cut:]


def _emit_fence(char, info, body):
    """Re-emit one fenced code block verbatim, with a fence long enough to contain it."""
    longest = max((len(run) for line in body
                   for run in re.findall(re.escape(char) + "+", line)), default=0)
    rail = char * max(3, longest + 1)
    return "\n".join([rail + info, *body, rail])


def _split_fences(text):
    """Split markdown into ("prose", str) and ("code", char, info, lines) segments.

    Fenced code is found by scanning LINES, not by matching a regex across the whole
    document: only a line-anchored scan can tell an opening fence from three backticks
    quoted in a sentence, pair a fence with a closer of the same character and at least the
    same length, and leave nested fences intact.
    """
    lines = text.split("\n")
    segments, prose, index = [], [], 0
    if lines and lines[0].strip() == "---":
        # YAML front matter: keep the keys as plain text, drop the "---" rails so the setext
        # pass cannot read the closing rail as an underline for the last key.
        for end in range(1, len(lines)):
            if lines[end].strip() == "---":
                prose, index = lines[1:end], end + 1
                break
    while index < len(lines):
        opened = FENCE.match(lines[index])
        if not opened or (opened.group(2)[0] == "`" and "`" in opened.group(3)):
            prose.append(lines[index])
            index += 1
            continue
        indent, char, info = opened.group(1), opened.group(2)[0], opened.group(3).strip()
        width, body = len(opened.group(2)), []
        index += 1
        while index < len(lines):
            closer = lines[index].strip()
            if closer and closer == char * len(closer) and len(closer) >= width:
                index += 1
                break
            body.append(_strip_indent(lines[index], len(indent)))
            index += 1
        else:
            # Unclosed fence: CommonMark runs it to end of input. Emit it closed.
            while body and not body[-1].strip():
                body.pop()
        segments.append(("prose", "\n".join(prose)))
        segments.append(("code", char, info, body))
        prose = []
    segments.append(("prose", "\n".join(prose)))
    return segments


def _minify_prose(text, keep_lines):
    """Flatten one run of prose - everything between two fenced code blocks.

    Ordered passes. ORDER MATTERS:

    1. Shield inline `spans` FIRST, replacing each with a placeholder ("\\x00<number>\\x00" -
       characters that cannot appear in normal text), so no later pass rewrites code content
       (a "*" in code must not be treated as emphasis, a "-" must not be treated as a bullet).
    2. HTML comments carry no rendered content; drop them.
    3. Setext headings ("Title" underlined with === or ---) BEFORE the horizontal-rule pass,
       because a "---" underline would otherwise be misread as a rule and deleted, orphaning
       the title.
    4. ATX headings ("## Title") -> "Title: ".
    5. Tables: delete the |---|---| alignment row (pure formatting), then terminate each data
       row ("| a | b |") with " ;" - the pipes themselves already separate cells.
    6. Bullet list items lose their marker, which is pure decoration, and gain the " ;"
       terminator. An ORDERED marker ("1.") is left alone: the number is content, it already
       separates one item from the next, and stripping it is what silently ate the "10." from
       a heading such as "## 10. Local Harness Example" - the number of any heading or item
       that ends up first in the flattened line is indistinguishable from a list marker on a
       second run, so a rule that rewrites it cannot be idempotent.
    7. Blockquote markers (">") and horizontal rules are formatting; removed.
    8. Flatten to one line NOW, while the remaining transforms are all inline ones. Doing it
       here is what makes the tool idempotent on hard-wrapped markdown: a link or an emphasis
       span broken across two source lines is one line by the time it is matched.
    9. Images/links: "![alt](url)" and "[text](url)" keep their text; external urls are kept
       as "text (url)", same-document "#anchor" targets are dropped entirely.
    10. Emphasis markers (**bold**, _italic_, ~~strike~~) are decoration; unwrapped.
    11. Restore the shielded spans, each with a backtick run long enough to hold its content.
    """
    shielded = []

    def stash(match):
        # Store code content aside; return an un-typeable placeholder to hold its spot.
        shielded.append(match.group(2))
        return "\x00%d\x00" % (len(shielded) - 1)

    def restore(match):
        code = re.sub(r"\s+", " ", shielded[int(match.group(1))]).strip()
        if not code:
            return ""
        longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
        pad = " " if code.startswith("`") or code.endswith("`") else ""
        return "{0}{1}{2}{1}{0}".format("`" * (longest + 1), pad, code)

    text = CODE_SPAN.sub(stash, text)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"(?m)^(?!\s*$)(.+)\n(=+|-+)\s*$", r"\1: ", text)
    text = re.sub(r"(?m)^#{1,6}\s*(.+?)\s*#*\s*$", r"\1: ", text)
    text = re.sub(r"(?m)^\s*\|?[\s:|-]*-[\s:|-]*\|[\s:|-]*$", "", text)
    text = re.sub(r"(?m)^(\s*\|.+\|)\s*$", r"\1 ;", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+(.*)$", r"\1 ;", text)
    text = re.sub(r"(?m)^\s*>+\s?", "", text)
    text = re.sub(r"(?m)^\s*([-*_]\s*){3,}$", "", text)
    text = _flatten(text, keep_lines)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\[([^\]]+)\]\(#[^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"~~(.+?)~~", r"\1", text)
    text = EM_STAR.sub(r"\1", text)
    text = EM_UNDERSCORE.sub(r"\1", text)
    return re.sub(r"\x00(\d+)\x00", restore, text)


def minify_md(text, keep_lines=False):
    """Minify a Markdown document string; returns the flattened text (no header line).

    Prose flattens to a single line. Fenced code blocks do NOT: whitespace inside a fence is
    semantic (Python indentation, YAML nesting, shell heredocs), so each fenced block is
    carried through byte for byte - info string, indentation and all - on its own lines,
    exactly as a JavaScript minifier leaves the inside of a string literal alone. A document
    with no fenced code therefore still minifies to one line.
    """
    parts = []
    for segment in _split_fences(text):
        if segment[0] == "prose":
            flattened = _minify_prose(segment[1], keep_lines)
            if flattened:
                parts.append(flattened)
        else:
            parts.append(_emit_fence(*segment[1:]))
    return "\n".join(parts)


def main(argv=None):
    """CLI entry point: parse arguments, minify, verify fail-closed, write, report.

    Steps, in order:
      1. Read the input file (UTF-8).
      2. Decide the format: --format wins; "auto" means .html/.htm -> html, else markdown.
         --drop selectors only make sense for HTML and are rejected otherwise.
      3. Minify with the matching function above.
      4. Verify every --require-pattern: collect the set of regex matches from the SOURCE
         and from the OUTPUT; any match present in the source but absent from the output
         aborts with exit code 2 and writes NOTHING (fail closed).
      5. Write the output (default path: "<input stem>_minified.md" beside the input) and
         print a before/after report - human-readable, or JSON with --json.
    """
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input")
    ap.add_argument("--out")
    ap.add_argument(
        "--mirror-out",
        action="append",
        default=[],
        help="additional path receiving the exact same verified output (repeatable)",
    )
    ap.add_argument("--format", choices=("auto", "html", "md"), default="auto")
    ap.add_argument("--drop", action="append", default=[],
                    help="HTML selector to exclude: #id, .class, or tag (repeatable)")
    ap.add_argument("--require-pattern", action="append", default=[],
                    help="regex; every source match must survive into the output (repeatable)")
    ap.add_argument("--keep-lines", action="store_true")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)

    src = Path(args.input)
    text = src.read_text(encoding="utf-8")
    fmt = args.format
    if fmt == "auto":
        fmt = "html" if src.suffix.lower() in (".html", ".htm") else "md"
    if args.drop and fmt != "html":
        ap.error("--drop selectors apply to HTML input only")

    body = minify_html(text, args.drop, args.keep_lines) if fmt == "html" \
        else minify_md(text, args.keep_lines)

    out_text = body + "\n"

    # Fail-closed completeness check: nothing is written when a required token was lost.
    missing = {}
    for pat in args.require_pattern:
        lost = sorted(set(re.findall(pat, text)) - set(re.findall(pat, out_text)))
        if lost:
            missing[pat] = lost
    if missing:
        print(json.dumps({"pass": False, "missing": missing}, indent=2) if args.as_json
              else "FAIL: source matches missing from output: %s" % missing)
        sys.exit(2)

    dest = Path(args.out) if args.out else src.with_name(src.stem + "_minified.md")
    destinations = [dest, *(Path(value) for value in args.mirror_out)]
    destination_keys = [str(path.absolute()).casefold() for path in destinations]
    if len(destination_keys) != len(set(destination_keys)):
        ap.error("--out and --mirror-out paths must be distinct")
    for output_path in destinations:
        output_path.write_text(out_text, encoding="utf-8", newline="")

    report = {
        "pass": True, "out": str(dest), "format": fmt,
        "mirror_out": [str(path) for path in destinations[1:]],
        "bytes_in": len(text.encode("utf-8")), "bytes_out": len(out_text.encode("utf-8")),
        "words_in": len(text.split()), "words_out": len(out_text.split()),
        "patterns_verified": len(args.require_pattern),
    }
    report["reduction"] = round(1 - report["bytes_out"] / max(report["bytes_in"], 1), 3)
    print(json.dumps(report, indent=2) if args.as_json else
          "%s%s: %d -> %d bytes (%.0f%% smaller), %d patterns verified" % (
              dest,
              " + %d mirror(s)" % len(args.mirror_out) if args.mirror_out else "",
              report["bytes_in"], report["bytes_out"],
              report["reduction"] * 100, report["patterns_verified"]))


if __name__ == "__main__":
    main()
