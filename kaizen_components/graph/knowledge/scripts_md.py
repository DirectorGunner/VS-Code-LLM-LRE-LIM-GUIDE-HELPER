"""Source definitions for JavaScript, PowerShell, shell and uncompiled TypeScript, plus Markdown sections. JavaScript and TypeScript patterns ignore comments and literal interiors; Markdown headings inside fenced code never create sections."""
import re

LABEL_LIMIT = 60
HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
TS_FUNCTION = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)", re.M)
TS_CLASS = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M)
TS_ARROW = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*(?:async\s*)?(?:\([^)\n]*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^=\n]+)?=>", re.M)
PS_FUNCTION = re.compile(r"^\s*function\s+([\w-]+)", re.M | re.I)
SH_FUNCTION = re.compile(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\)\s*\{|^\s*function\s+([A-Za-z_]\w*)", re.M)
PATTERNS = {
    "typescript": ([TS_FUNCTION, TS_ARROW], TS_CLASS),
    "javascript": ([TS_FUNCTION, TS_ARROW], TS_CLASS),
    "powershell": ([PS_FUNCTION], None),
    "shell": ([SH_FUNCTION], None),
}
LEXED = frozenset(("typescript", "javascript"))
REGEX_AFTER = frozenset("(,=:[!&|?{};+-*%<>~^")
REGEX_KEYWORDS = frozenset(("return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "yield", "await", "instanceof"))


def blank_code(text):
    """JavaScript or TypeScript text with every comment, the interior of every string and regular expression literal and
    the text of every template literal replaced by spaces, newlines kept, so positions and lines stay where they were and
    a definition pattern matches only in code. Quotes stay and a template's ${} expressions stay code. The scan keeps one frame per nesting: the open brace
    count of a stretch of code, or None for a template's text."""
    out, i, n, last = list(text), 0, len(text), -1
    frames: list[int | None] = [0]
    while i < n:
        char, step = text[i], 1
        if frames[-1] is None:
            if char == "`":
                frames.pop()
                last = i
            elif text.startswith("${", i):
                frames.append(0)
                last, step = i + 1, 2
            else:
                step = 2 if char == "\\" else 1
                blank(out, i, i + step)
        elif text.startswith(("//", "/*"), i):
            step = comment_end(text, i) - i
            blank(out, i, i + step)
        elif char in "'\"" or char == "/" and regex_may_start(text, last):
            inner, end = literal_end(text, i)
            blank(out, i + 1, inner)
            last, step = end - 1, end - i
        elif char == "`":
            frames.append(None)
        elif char == "}" and frames[-1] == 0 and len(frames) > 1:
            frames.pop()
        else:
            if char in "{}":
                frames[-1] = max(frames[-1] + (1 if char == "{" else -1), 0)
            last = last if char.isspace() else i
        i += step
    return "".join(out)


def blank(out, start, end):
    for index in range(start, min(end, len(out))):
        if out[index] != "\n":
            out[index] = " "


def comment_end(text, start):
    """The index past the comment opening at start: a line comment stops before its newline, a block comment after its
    closing */, and either one unclosed at the end of the text."""
    end = text.find("\n" if text[start + 1] == "/" else "*/", start + 2)
    return len(text) if end < 0 else end if text[start + 1] == "/" else end + 2


def regex_may_start(text, last):
    """Whether a slash after the code character at last opens a regular expression rather than dividing: at the start of
    the text, after an operator, an opening bracket, a comma or a semicolon, or after a keyword such as return."""
    if last < 0 or text[last] in REGEX_AFTER:
        return True
    start = last
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] in "_$"):
        start -= 1
    return text[start:last + 1] in REGEX_KEYWORDS


def literal_end(text, start):
    """Where the interior of the string or regular expression literal opening at start ends, and the index past the
    literal: a string closes at its quote, a regular expression at a slash outside a character class, a backslash escapes
    the character after it, and a literal unclosed at its line's end stops there."""
    quote, i, n, in_class = text[start], start + 1, len(text), False
    while i < n and text[i] != "\n":
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == quote and not in_class:
            return i, i + 1
        if quote == "/" and text[i] in "[]":
            in_class = text[i] == "["
        i += 1
    return min(i, n), min(i, n)


def extract_script(revision, path, text, lang):
    """Function and class nodes from definition patterns matched in code."""
    function_patterns, class_pattern = PATTERNS[lang]
    code = blank_code(text) if lang in LEXED else text
    for pattern in function_patterns:
        for match in pattern.finditer(code):
            name = next(group for group in match.groups() if group)
            revision.add_symbol(path, name, "function", path)
    if class_pattern is not None:
        for match in class_pattern.finditer(code):
            revision.add_symbol(path, match.group(1), "class", path)


def extract_markdown(revision, path, text):
    """Section nodes and source text, with heading ordinals counted only outside fenced code."""
    source, ordinal, body, fenced = path, 0, [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else HEADING.match(line)
        if heading:
            revision.set_text(source, "\n".join(body).strip(), "")
            ordinal += 1
            source = f"{path}#{ordinal}"
            revision.nodes[source] = {"kind": "section", "lang": "markdown", "label": heading.group(2)[:LABEL_LIMIT], "parent": path}
            body = [heading.group(2)]
        else:
            body.append(line)
    revision.set_text(source, "\n".join(body).strip(), "")
