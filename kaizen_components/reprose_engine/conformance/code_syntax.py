"""Code syntax: each code block's normalized language and the class of code it holds.

Classes:

- ``complete``: the code parses as a whole in its language;
- ``fragment``: an excerpt that parses only inside a wrapper, such as Python statements in a function body, an XML
  element sequence under a synthetic root or JSON members inside braces, or, for a language checked only lexically,
  code whose delimiters do not balance;
- ``transcript``: an interactive session, whose Python input compiles once its prompts are stripped;
- ``pseudocode`` and ``illustration``: code not meant to run, by its label: pseudocode, plain text, output,
  tracebacks, diffs, HTTP messages and diagrams;
- ``unparsed``: code its parser refuses, code with no language, or a language with no parser available.

Python is compiled, which runs nothing and catches what parsing alone accepts, such as a return outside a function;
JSON is strict JSON first, then JSON with comments and trailing commas (JSONC, and JSON5 as far as that reaches); TOML
uses ``tomllib``; YAML uses PyYAML's ``safe_load``; XML uses ElementTree. Other languages are checked lexically
through Pygments: an error token leaves code unparsed, and for them complete means no error token and balanced
delimiters. PyYAML and Pygments are optional, and without them those languages stay unparsed. Nothing is a compile
gate: unparsed code is a finding for review, never a failure.

The fence label aliases and the labels that name a transcript or an illustration are the content templates'
(``common/code_labels.toml``).
"""

import json
import re
import textwrap
import tomllib
import warnings
import xml.etree.ElementTree as ElementTree

from . import templates

CLASSES = ("complete", "fragment", "transcript", "pseudocode", "illustration", "unparsed")
# Labels kept as they are rather than named by Pygments: the names this module's own parsers read, and pseudocode.
OWN = {"python", "json", "jsonc", "json5", "pseudocode"}
PROMPT = re.compile(r"(?:>>>|\.\.\.)(?: |$)")
FIRST_PROMPT = re.compile(r">>>(?: |$)")
# A label's first word ends at a space or a comma, as in mdBook's ``rust,editable,ignore``.
WORD = re.compile(r"[^\s,]+")
COMMENTS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
TRAILING_COMMAS = re.compile(r'"(?:\\.|[^"\\])*"|,(?=\s*[\]}])')
OPENERS, CLOSERS = "([{", ")]}"
# A parser refuses code by raising one of these; deep nesting can exhaust its recursion.
REFUSALS = (SyntaxError, ValueError, OverflowError, RecursionError, MemoryError)


def language(label):
    """The normalized language a fence label names, or "" for none: the language the content templates' alias names
    (``common.code_labels.aliases``), a transcript or illustration label as it is, or else the label lowercased, then
    named by Pygments when it knows it."""

    found = WORD.search(label or "")
    word = found.group(0).lower().strip("{}.") if found else ""
    aliases = templates.mapping("common.code_labels.aliases")
    if word in aliases:
        return aliases[word]
    if not word or word in templates.word_set("common.code_labels.transcripts") or word in templates.word_set(
            "common.code_labels.illustrations") or word in OWN:
        return word
    try:
        from pygments.lexers import get_lexer_by_name
        from pygments.util import ClassNotFound
    except ImportError:
        return word
    try:
        return get_lexer_by_name(word).aliases[0]
    except ClassNotFound:
        return word


def _result(name, kind, parser=None, detail=""):
    return {"language": name, "class": kind, "parser": parser, "detail": detail}


def _refusal(exc):
    if isinstance(exc, SyntaxError) and exc.lineno:
        return f"line {exc.lineno}: {exc.msg}"
    return " ".join(str(exc).split())[:200] or type(exc).__name__


def _compiles(source):
    """Whether Python source compiles, and the refusal when it does not. Compiling runs nothing; it also catches
    what parsing alone accepts, such as a return outside a function."""

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compile(source, "<example>", "exec", dont_inherit=True)
        return ""
    except REFUSALS as exc:
        return _refusal(exc)


def _python(code, name):
    lines = code.splitlines()
    # A lone "..." line is an Ellipsis placeholder; only a ">>>" prompt starts a session.
    if any(FIRST_PROMPT.match(line) for line in lines):
        typed = "\n".join(line[4:] if len(line) > 3 else "" for line in lines if PROMPT.match(line)) + "\n"
        failure = _compiles(typed)
        if failure and _compiles("async def _():\n" + textwrap.indent(typed, "    ")):
            return _result(name, "unparsed", "python", failure)
        return _result(name, "transcript", "python")
    failure = _compiles(code)
    if not failure:
        return _result(name, "complete", "python")
    body = textwrap.dedent(code)
    if not _compiles(body) or not _compiles("async def _():\n" + textwrap.indent(body, "    ")):
        return _result(name, "fragment", "python")
    return _result(name, "unparsed", "python", failure)


def _tolerant(code):
    """JSON text with its comments, then its trailing commas, removed, leaving strings alone."""

    for pattern in (COMMENTS, TRAILING_COMMAS):
        code = pattern.sub(lambda match: match.group(0) if match.group(0).startswith('"') else "", code)
    return code


def _json(code, name):
    for kind, text in (("complete", code), ("fragment", "{" + code + "}"), ("fragment", "[" + code + "]")):
        for tolerant in (False, True):
            try:
                json.loads(_tolerant(text) if tolerant else text)
            except REFUSALS:
                continue
            return _result(name, kind, "json", "comments or trailing commas" if tolerant else "")
    return _lexical(code, name) if name == "json5" else _result(name, "unparsed", "json", "not JSON")


def _xml(code, name):
    try:
        ElementTree.fromstring(code.encode("utf-8"))
        return _result(name, "complete", "xml")
    except REFUSALS as exc:
        failure = _refusal(exc)
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", code)
    try:
        ElementTree.fromstring(("<fragment>" + body + "</fragment>").encode("utf-8"))
        return _result(name, "fragment", "xml")
    except REFUSALS:
        return _result(name, "unparsed", "xml", failure)


def _yaml(code, name):
    try:
        import yaml
    except ImportError:
        return _result(name, "unparsed", None, "no YAML parser installed")
    try:
        list(yaml.safe_load_all(code))
        return _result(name, "complete", "yaml")
    except (yaml.YAMLError, *REFUSALS) as exc:
        return _result(name, "unparsed", "yaml", _refusal(exc))


def _toml(code, name):
    try:
        tomllib.loads(code)
        return _result(name, "complete", "tomllib")
    except REFUSALS as exc:
        return _result(name, "unparsed", "tomllib", _refusal(exc))


def _lexical(code, name):
    try:
        from pygments.lexers import get_lexer_by_name
        from pygments.token import Error, Punctuation
        from pygments.util import ClassNotFound
    except ImportError:
        return _result(name, "unparsed", None, "no lexer installed")
    try:
        lexer = get_lexer_by_name(name)
    except ClassNotFound:
        return _result(name, "unparsed", None, f"no parser for {name}")
    stack, balanced = [], True
    for kind, value in lexer.get_tokens(code):
        if kind in Error:
            return _result(name, "unparsed", "pygments", f"unexpected {value.strip()[:40]!r}")
        if kind in Punctuation:
            for character in value:
                if character in OPENERS:
                    stack.append(character)
                elif character in CLOSERS:
                    balanced = balanced and bool(stack) and OPENERS[CLOSERS.index(character)] == stack.pop()
    if balanced and not stack:
        return _result(name, "complete", "pygments")
    return _result(name, "fragment", "pygments", "delimiters do not balance")


PARSERS = {"python": _python, "pycon": _python, "json": _json, "jsonc": _json, "json5": _json, "xml": _xml,
           "yaml": _yaml, "toml": _toml}


def classify(code, label):
    """The normalized language and class of one code block's content, the code without its fence lines."""

    name = language(label)
    if not name:
        return _result(name, "unparsed", None, "no language")
    if name == "pseudocode":
        return _result(name, "pseudocode")
    if name in templates.word_set("common.code_labels.illustrations"):
        return _result(name, "illustration")
    if name in templates.word_set("common.code_labels.transcripts") and name not in PARSERS:
        return _result(name, "transcript")
    return PARSERS.get(name, _lexical)(code, name)


def content(raw_block, fenced, closed):
    """A code block's content: a fence's lines inside its fence lines, less the fence's indentation, or an indented
    block's lines less their indentation. The blank lines that end the block's range are not content."""

    lines = raw_block.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if not fenced:
        return textwrap.dedent("\n".join(lines) + "\n") if lines else ""
    indent = len(lines[0]) - len(lines[0].lstrip(" "))
    body = lines[1:-1] if closed else lines[1:]
    return "".join(line[min(indent, len(line) - len(line.lstrip(" "))):] + "\n" for line in body)
