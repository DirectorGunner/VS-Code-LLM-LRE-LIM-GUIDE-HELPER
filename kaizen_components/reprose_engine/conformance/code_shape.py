"""Code shape: whether a fence's code reads as code of the language a reader would take by default.

A reader of a language's documentation takes an unlabelled example to be in that language unless the text before it
says otherwise or the example plainly is something else. The engine's page and subject defaults hold the same way:
the text before the block does not say that output follows (``announces_output``), the code is no whole document of
another language (``other_document``), it reads as no output, diagram, grammar or prose (``not_code``), and, for a
language whose parser checks it only lexically, a line of it reads as a statement of the language (``shows``): a
statement keyword begins it, or a C-family line ends in ``;``, while braces alone show nothing, since JSON, TOML,
build files, grammars and debugger output hold them too. Comments and strings are set aside by the language's own
lexer before a line is read, so English in them is no evidence either way.

The cues are the content templates' (``common/code_shapes.toml``), and the C family the defect checks' own
(``common/code_defects.toml``); the lexers and parsers that read the code stay here.
"""

import ast
import tomllib
import warnings

from . import code_syntax, templates

DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)


def _lines(content, language):
    """Each line of the code as its lexer reads it: its text with comments and strings blanked, and its tokens other
    than whitespace and comments, each (kind, value). None when no lexer reads the language."""

    try:
        from pygments.lexers import get_lexer_by_name
        from pygments.token import Comment, String
        from pygments.util import ClassNotFound
    except ImportError:
        return None
    try:
        lexer = get_lexer_by_name(language)
    except ClassNotFound:
        return None
    lines, text, tokens = [], [], []
    for kind, value in lexer.get_tokens(content):
        for index, part in enumerate(value.split("\n")):
            if index:
                lines.append(("".join(text), tokens))
                text, tokens = [], []
            hidden = kind in Comment or kind in String
            text.append(" " * len(part) if hidden else part)
            if part.strip() and kind not in Comment:
                tokens.append((kind, part.strip()))
    lines.append(("".join(text), tokens))
    return lines


def _statement(language, text, tokens):
    """Whether one line reads as a statement: a C-family line ends in a statement ending (";"), or the line begins
    with a keyword other than a constant before a name, a keyword, a string or a mark the templates let follow it, as
    ``fn main``, ``pub struct``, ``if false``, ``extern "C"``, ``impl<T>`` and ``unsafe {`` do. Braces alone are no
    statement, since JSON, TOML, build files, grammars and debugger output hold them too."""

    from pygments.token import Keyword, Name, String

    if language in templates.word_set("common.code_defects.c_family") and text.rstrip().endswith(
            templates.words("common.code_shapes.statement_endings")):
        return True
    if len(tokens) < 2 or tokens[0][0] not in Keyword or tokens[0][0] in Keyword.Constant:
        return False
    kind, value = tokens[1]
    return (kind in Name or kind in Keyword or kind in String
            or value.startswith(templates.words("common.code_shapes.after_keyword")))


def shows(content, language):
    """Whether a line of code reads as a statement of a language whose parser checks it only lexically, by its lexer
    with comments and strings set aside, so output, a grammar or notation the lexer also reads shows nothing."""

    lines = _lines(content, language)
    return bool(lines) and any(_statement(language, text, tokens) for text, tokens in lines)


def announces_output(citing):
    """Whether the text before a block ends by saying that what follows is output, as "This will print:" does."""

    last = citing.strip().split("\n")[-1] if citing.strip() else ""
    return bool(templates.pattern("common.code_shapes.announces_output").search(last))


def _words(tokens):
    """The longest run of plain lower-case words on one line."""

    if not tokens:
        return 0
    from pygments.token import Keyword, Name

    best = count = 0
    word = templates.pattern("common.code_shapes.plain_word")
    for kind, value in tokens:
        count = count + 1 if (kind in Name or kind in Keyword) and word.fullmatch(value) else 0
        best = max(best, count)
    return best


def not_code(content, language):
    """What the code reads as instead of code, by its own lines: "output" when its first line is a compiler's, a test
    run's or a debugger's, "a diagram", "a grammar" or "prose"; else None."""

    first = next((line for line in content.split("\n") if line.strip()), "")
    if templates.pattern("common.code_shapes.output_first_line").match(first):
        return "output"
    lines = _lines(content, language) or [(line, []) for line in content.split("\n")]
    diagram = templates.pattern("common.code_shapes.diagram_line")
    grammar = templates.pattern("common.code_shapes.grammar_rule")
    prose = templates.pattern("common.code_shapes.prose_line")
    sentence = templates.number("common.code_shapes.sentence_words")
    declares = language in templates.word_set("common.code_shapes.declaring_languages")
    endings = templates.words("common.code_shapes.code_line_endings")
    for text, tokens in lines:
        if diagram.search(text):
            return "a diagram"
        if not declares and grammar.match(text):
            return "a grammar"
        if prose.match(text) or _words(tokens) >= sentence and not text.rstrip().endswith(endings):
            return "prose"
    return None


def _yaml_document(text):
    """Whether YAML reads the text as a mapping of at least two plain keys or a list of at least two items."""

    try:
        import yaml
    except ImportError:
        return False
    try:
        value = yaml.safe_load(text)
    except (yaml.YAMLError, *code_syntax.REFUSALS):
        return False
    if isinstance(value, dict):
        plain = templates.pattern("common.code_shapes.plain_key")
        return len(value) >= 2 and all(isinstance(key, str) and plain.fullmatch(key) for key in value)
    return isinstance(value, list) and len(value) >= 2


def other_document(content, language):
    """Another language than ``language`` the code is a whole document of: a Python module that defines or imports
    something, a TOML document, or a YAML document ``_yaml_document`` takes; else None."""

    text = content.strip()
    found = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
        if any(isinstance(node, DEFINITIONS) for node in tree.body):
            found = "python"
    except code_syntax.REFUSALS:
        pass
    if not found and "=" in text:
        try:
            found = "toml" if tomllib.loads(text) else None
        except (tomllib.TOMLDecodeError, *code_syntax.REFUSALS):
            pass
    if not found and _yaml_document(text):
        found = "yaml"
    return found if found != language else None
