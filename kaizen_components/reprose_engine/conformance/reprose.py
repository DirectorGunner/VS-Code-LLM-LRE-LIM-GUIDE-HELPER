"""Code the Reprose parser finds inside prose, for code-in-prose findings.

The Reprose authoring parser marks what it reads as functional, such as code, commands, paths and declarations, as
immutable. It marks generously, since marking protects text from rewriting, so a line of a top-level paragraph that it
leaves with no prose at all holds code merged into prose only when, once its code spans, links, tags and URLs are set
aside, what is left also shows code syntax: a call or index, member access used as a call or assignment, a
comparison, logical or assignment operator, a closing semicolon, a brace, a snake_case name, or two or more command
flags. A line that also holds prose holds code merged into it when what is left holds a statement no sentence holds: a
signature opening its body or a braced statement, as when a function follows a sentence. The parser may leave such a
statement's braces and semicolons in prose, so the whole line is read. The ranges are byte offsets of each line's text
without its surrounding space, for the defects checks to report with their lines.

The code syntax and the statements are the content templates' (``common/prose_code.toml``), and the parser reads the
same catalog under the common profile.
"""

import bisect
import re

from . import templates
from .markdown import physical_lines

# Code spans, inline and reference links and images, tags and autolinks, and bare URLs.
MARKUP = re.compile(r"(`+).+?\1|!?\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])|<[^<>\n]+>|(?:https?|ftp|mailto):[^\s<>)]+")


def prose_code(raw, rel, blocks):
    """Byte ranges of the top-level paragraph lines that hold code merged into prose: a line the Reprose parser leaves
    with no prose that shows code syntax, or a line that also holds prose and holds a statement."""

    from kaizen_components.reprose_engine.markdown.document_api import parse_document

    document = parse_document(raw, rel, catalog=templates.catalog())
    prose = {span.line_index for span in document.spans if span.kind == "prose" and span.text.strip()}
    offsets, contents = physical_lines(raw)
    statement = templates.pattern("common.prose_code.statement")
    code = templates.pattern("common.prose_code.code_syntax")
    found = []
    for block in blocks:
        if block["kind"] != "paragraph":
            continue
        for index in range(block["line"], bisect.bisect_left(offsets, block["end"])):
            line = contents[index]
            if not (statement if index + 1 in prose else code).search(MARKUP.sub(" ", line)):
                continue
            start = offsets[index] + len(line[:len(line) - len(line.lstrip())].encode("utf-8"))
            found.append([start, offsets[index] + len(line.rstrip().encode("utf-8"))])
    return found
