"""Code language: the language a reader takes a fence that names none to be in.

A reader of technical documentation takes for granted what language an unlabelled example is in: a shell session or a
tool's commands show their own form, the text introducing an example names its language or its file ("Add this to
`Cargo.toml`:"), a whole JSON document is JSON, a page whose other examples are labelled C# holds C#, and an example in
Python's documentation is Python unless its text says otherwise. The engine reads a fence with no label the same way,
from the strongest evidence to the weakest (``RULES``), and keeps a language only when its parser reads the code or
refuses it only for damage the block's own findings name (``defects.explains``):

- ``session``: the code's first line is a shell prompt (``$``) before a command, a ``console`` session, Python's
  (``>>>``), a ``pycon`` session, or PowerShell's (``PS>``), a ``ps1con`` session;
- ``command``: each line runs a command-line tool (``command_tools``) or sets the shell's environment (``export
  NAME=``, or ``NAME=value``, never ``==``, before a tool, a lower-case command or a program's path), where a line
  ending in a backslash continues onto the next and a comment line is passed, ``bash``;
- ``cited``: the prose right before the block, never before an earlier block of a run, since a run of blocks is often
  tabs in different languages, mentions one language and labels it: by a file name whose extension Pygments gives a
  language a reader knows and a check can verify (``file_languages``, never plain text or Markdown), anywhere in it,
  or by its name as prose writes it (``language_names``), as a shell ("terminal", "shell", "command line") or the
  Windows command prompt, where the name labels the code rather than mentions it, as "the Rust compiler" does
  (``labels``). A passing mention of another language leaves the text naming none. Its links' destinations and URLs
  are left out;
- ``document``: the code is a whole JSON object or array, a whole XML document (``html`` when its root is an HTML
  element), or a whole TOML document whose first line is a table header;
- ``page``: the page's labelled code names one language;
- ``subject``: the language the documentation is about: the one its skill name names, or a product root's folder
  name, else the one that nine in ten of at least twenty labelled blocks of that root name; a product root that gives
  none takes the skill's.

Shell, transcript, plain text, illustration and Markdown labels are never page or subject evidence, since commands
and output sit beside any language's code. The cited, page and subject rules take only code of more than one word,
since an export can turn a value such as ``Yes`` into a block. A reader takes the page's or the documentation's
language for an example unless the text before it says otherwise or the example plainly is something else, so the page
and subject defaults hold only where the text before the block labels no other language without labelling theirs too,
names no plain text or Markdown file whose content the code would be and does not say that output follows, and the
code is no other language's whole document and reads as no output, diagram, grammar or prose; a language whose parser
checks it only lexically, such as Rust or C++, also needs a line that reads as its statement, since such a lexer reads
output and English too (``code_shape``). A header file name (``.h``) names C++ where the subject is C++ or the page
names a C++ source file or C++ itself, and C otherwise. A fence the evidence does not settle is left for round 1's
repair model to label, and so is an indented block, which cannot carry a label.

``infer`` sets the language on the inventory's code items, so the audit reads each block in it, and ``repairs`` makes
each one the engine's label repair, which writes the language into the fence and cites the fence's
``missing_language`` finding.

The evidence is the content templates' (``common/code_evidence.toml``): the session prompts, the command-line tools,
the shell environment forms, the TOML table header, the language names and shell words, the caption and label forms,
the name words, the file languages, the C++ file names, the labels that are no evidence, the HTML elements and the
subject thresholds; the transcript and illustration labels are ``common/code_labels.toml``'s and the C family
``common/code_defects.toml``'s.
"""

import functools
import json
import posixpath
import re
import tomllib
import xml.etree.ElementTree as ElementTree

from . import code_shape, code_syntax, defects, templates
from .contracts import decode

RULES = ("session", "command", "cited", "document", "page", "subject")
LINKS = re.compile(r"\]\([^)]*\)|<?https?://[^\s)>]+>?|\bwww\.[^\s)]+")
TOKEN = re.compile(r"[\w./*+-]+")
# A file name: a stem holding a letter, of two or more characters, then an extension starting with a letter, so
# abbreviations such as "e.g." and versions such as 1.0.7 are no file names.
FILE_NAME = re.compile(r"(?=[\w.-]*[A-Za-z][\w.-]*\.)[\w.-]{2,}\.[A-Za-z][A-Za-z0-9+]*")
CITING = ("paragraph", "heading", "list", "blockquote")
WHY = {
    "session": "Its first line begins with the prompt \"{evidence}\".",
    "command": "Each line runs a command-line tool, such as \"{evidence}\".",
    "cited": "The text before it names \"{evidence}\".",
    "document": "The code is a whole {evidence} document.",
    "page": "The other code blocks of its page are labelled {evidence}.",
    "subject": "The documentation is about {evidence}.",
}


def _names():
    """Language names as prose writes them and the language each names."""

    return templates.mapping("common.code_evidence.language_names")


@functools.lru_cache(maxsize=1)
def _name():
    """A language name as a whole word in its own case, longer names tried first, so C++ is never read as C."""

    names = sorted(_names(), key=len, reverse=True)
    return re.compile(r"(?<![\w#+-])(" + "|".join(re.escape(name) for name in names) + r")(?![\w#+-])")


@functools.lru_cache(maxsize=1)
def _file_languages():
    """The languages a file name counts for: each language a name names and the templates' file languages."""

    return frozenset(_names().values()) | templates.word_set("common.code_evidence.file_languages")


@functools.lru_cache(maxsize=1)
def _not_evidence():
    """The labels that are no page or subject evidence: transcripts, illustrations and the templates' others."""

    return (templates.word_set("common.code_labels.illustrations")
            | templates.word_set("common.code_labels.transcripts")
            | templates.word_set("common.code_evidence.not_evidence"))


def prose_name(language):
    """A language as prose names it, such as C++ for ``cpp``, or the language itself."""

    return next((name for name, value in _names().items() if value == language), language)


@functools.lru_cache(maxsize=None)
def _file_language(name):
    """The language Pygments gives a file name, or ""."""

    try:
        from pygments.lexers import get_lexer_for_filename
        from pygments.util import ClassNotFound
    except ImportError:
        return ""
    try:
        return code_syntax.language(get_lexer_for_filename(name).aliases[0])
    except (ClassNotFound, IndexError):
        return ""


def labels(text, match, caption):
    """Whether a name the match finds in a passage labels the code after it rather than mentions something else."""

    before = templates.pattern("common.code_evidence.label_before")
    after = templates.pattern("common.code_evidence.label_after")
    return caption or bool(before.search(text, 0, match.start())) or bool(after.match(text, match.end()))


def named(text, cpp=False):
    """Every language one passage of prose mentions, with the word that mentions it and whether it labels the code:
    a file name anywhere does, and a language's name or a shell word where ``labels`` holds; links and URLs are left
    out. A header file name names C++ when ``cpp`` holds, else C."""

    text = LINKS.sub("]", text)
    caption = len(text.split()) <= templates.number("common.code_evidence.caption_words")
    found, names = {}, _names()

    def add(language, word, labelling):
        if language not in found or labelling and not found[language][1]:
            found[language] = (word, labelling)

    for match in _name().finditer(text):
        add(names[match.group(1)], match.group(1), labels(text, match, caption))
    for key, language in templates.mapping("common.code_evidence.shells").items():
        for match in templates.pattern(key).finditer(text):
            add(language, match.group(0), labels(text, match, caption))
    for name, language in _file_names(text, cpp):
        if language in _file_languages():
            add(language, name, True)
    return found


def _file_names(text, cpp):
    """Each file name a passage holds, links and URLs aside, with the language Pygments gives it; a header file name
    names C++ when ``cpp`` holds, else C."""

    for token in TOKEN.findall(text):
        name = posixpath.basename(token.strip("*.+-"))
        if not FILE_NAME.fullmatch(name):
            continue
        language = _file_language(name)
        yield name, "cpp" if language == "c" and name.lower().endswith(".h") and cpp else language


def _session(content):
    """The prompt that opens the code's first line and the session language it gives, or None."""

    first = next((line for line in content.split("\n") if line.strip()), "")
    for key, language in templates.mapping("common.code_evidence.sessions").items():
        match = templates.pattern(key).match(first)
        if match:
            return match.group(1), language
    return None


def _shell_word(text):
    """The word that makes one line a shell line: a command-line tool, ``export``, or the command that environment
    assignments come before; else None."""

    match = templates.pattern("common.code_evidence.command").match(text)
    if match and match.group(1) in templates.word_set("common.code_evidence.command_tools"):
        return match.group(1)
    if templates.pattern("common.code_evidence.export").match(text):
        return "export"
    assigned = templates.pattern("common.code_evidence.assignments").match(text)
    word = text[assigned.end():].split()[0] if assigned else ""
    if not word or "=" in word:
        return None
    command = templates.pattern("common.code_evidence.assigned_command").fullmatch(word)
    return word if command or word in templates.word_set("common.code_evidence.command_tools") else None


def _command(content):
    """The first shell word when each line of the code is a shell line, else None."""

    first, continued = None, False
    for line in content.split("\n"):
        text = line.strip()
        if continued:
            continued = text.endswith("\\")
            continue
        if not text or text.startswith("#"):
            continue
        word = _shell_word(text)
        if word is None:
            return None
        first = first or word
        continued = text.endswith("\\")
    return first


def _document(content):
    text = content.strip()
    if text[:1] in "{[":
        try:
            value = json.loads(text)
        except ValueError:
            value = None
        if isinstance(value, (dict, list)):
            return "json"
    first = next((line.strip() for line in text.split("\n") if line.strip() and not line.strip().startswith("#")), "")
    if templates.pattern("common.code_evidence.toml_table").fullmatch(first):
        try:
            tomllib.loads(text)
        except (tomllib.TOMLDecodeError, ValueError):
            return None
        return "toml"
    if text[:1] == "<":
        try:
            root = ElementTree.fromstring(text.encode("utf-8"))
        except (ElementTree.ParseError, ValueError):
            return None
        return "html" if root.tag.lower() in templates.word_set("common.code_evidence.html_elements") else "xml"
    return None


def _labelled(items):
    """The languages labelled code names, by count, leaving out what is no evidence."""

    counts = {}
    for item in items:
        if item["label"].strip() and item["language"] and item["language"] not in _not_evidence():
            counts[item["language"]] = counts.get(item["language"], 0) + 1
    return counts


def _majority(counts):
    total = sum(counts.values())
    if total < templates.number("common.code_evidence.subject_blocks"):
        return None
    language, count = max(counts.items(), key=lambda pair: pair[1])
    return language if count * 100 >= templates.number("common.code_evidence.subject_percent") * total else None


def _named_subject(name):
    words = templates.mapping("common.code_evidence.name_words")
    found = {words[word] for word in re.split(r"[^a-z0-9]+", name.lower()) if word in words}
    return found.pop() if len(found) == 1 else None


def subjects(sources, skill, roots):
    """The language the documentation of each root is about, by root ("" for the skill's own), with what shows it:
    the root's name, else its labelled code, else, for a product root, the skill's."""

    counts = {root: {} for root in ["", *roots]}
    for source in sources:
        head = source["path"].split("/")[0]
        root = head if head in roots and "/" in source["path"] else ""
        for language, count in _labelled([item for unit in source["units"] for item in unit["code"]]).items():
            counts[root][language] = counts[root].get(language, 0) + count
    found = {}
    for root in ["", *roots]:
        name = root or skill
        language = _named_subject(name)
        if language:
            found[root] = (language, f"{prose_name(language)}, as its name {name} says")
            continue
        language = _majority(counts[root])
        if language:
            found[root] = (language, f"{prose_name(language)}, the language of nine in ten of its labelled blocks")
        elif root and "" in found:
            found[root] = found[""]
    return found


def _default_holds(content, citing, language, cpp):
    """Whether the page's or the subject's language holds for code as a reader's default does: the text before it
    labels no other language without labelling this one too, names no plain text or Markdown file whose content the
    code would be, and does not say that output follows, and the code is no other language's whole document and reads
    as code rather than output, a diagram, a grammar or prose (``code_shape``)."""

    cited = named(citing, cpp)
    others = {name for name, (_word, labelling) in cited.items() if labelling} - {language}
    if others and not cited.get(language, ("", False))[1]:
        return False
    content_files = templates.word_set("common.code_evidence.content_file_languages")
    if any(found in content_files for _name, found in _file_names(LINKS.sub("]", citing), cpp)):
        return False
    return not (code_shape.announces_output(citing) or code_shape.other_document(content, language)
                or code_shape.not_code(content, language))


def _reads(item, content, language, default=False):
    """The classification of code in a language when its parser reads it, or refuses it only for damage the block's
    own findings name; else None. A ``default`` language its parser checks only lexically needs a line of the code
    that reads as its statement (``code_shape.shows``)."""

    result = code_syntax.classify(content, language)
    if result["class"] != "unparsed":
        return (result if not default or result["parser"] != "pygments" or code_shape.shows(content, language)
                else None)
    if result["parser"] and defects.explains(dict(item, content=content, language_name=language,
                                                  **{key: result[key] for key in ("class", "parser", "detail")})):
        return result
    return None


def _citing(blocks, index, raw):
    """The text right before a block when it is prose: a later block of a run of code blocks takes none, since a run
    is often tabs in different languages."""

    if index == 0 or blocks[index - 1]["kind"] not in CITING:
        return ""
    return raw[blocks[index - 1]["start"]:blocks[index - 1]["end"]].decode("utf-8", "replace")


def _candidates(content, citing, page, subject, cpp):
    """Each language the evidence offers for one block, strongest first, as (rule, language, evidence)."""

    session = _session(content)
    if session:
        yield "session", session[1], session[0]
    tool = _command(content)
    if tool:
        yield "command", "bash", tool
    document = _document(content)
    if len(content.split()) < 2:
        if document:
            yield "document", document, prose_name(document)
        return
    cited = named(citing, cpp)
    if len(cited) == 1:
        language, (word, labelling) = next(iter(cited.items()))
        if labelling:
            yield "cited", language, word
    if document:
        yield "document", document, prose_name(document)
    if len(page) == 1:
        language = next(iter(page))
        yield "page", language, prose_name(language)
    if subject:
        yield "subject", subject[0], subject[1]


def infer(sources, skill, roots):
    """Set each parsed source's fences with no label to the language the evidence gives and its parser reads, with
    ``inferred`` naming the rule, the language and the evidence; every other code item's ``inferred`` stays None.
    ``sources`` are the inventory's sources, ``skill`` its skill name and ``roots`` its product roots."""

    found = subjects(sources, skill, roots)
    for source in sources:
        if source["role"] not in ("entrypoint", "markdown"):
            continue
        items = [item for unit in source["units"] for item in unit["code"]]
        if not any(item["fenced"] and not item["label"].strip() for item in items):
            continue
        raw = decode(source["bytes"])
        head = source["path"].split("/")[0]
        subject = found.get(head if head in roots and "/" in source["path"] else "")
        page = _labelled(items)
        cpp = bool(subject and subject[0] == "cpp") or "cpp" in page or bool(templates.pattern(
            "common.code_evidence.cpp_files").search(raw.decode("utf-8", "replace")))
        starts = {block["start"]: index for index, block in enumerate(source["blocks"])}
        for item in items:
            if not item["fenced"] or item["label"].strip() or item["start"] not in starts:
                continue
            content = code_syntax.content(raw[item["start"]:item["end"]], True, item["closed"])
            if not content.strip():
                continue
            citing = _citing(source["blocks"], starts[item["start"]], raw)
            for rule, language, evidence in _candidates(content, citing, page, subject, cpp):
                default = rule in ("page", "subject")
                if default and not _default_holds(content, citing, language, cpp):
                    continue
                result = _reads(item, content, language, default)
                if result is not None:
                    item.update({key: result[key] for key in ("language", "class", "parser", "detail")},
                                inferred={"rule": rule, "language": language, "evidence": evidence})
                    break


def repairs(inventory, findings):
    """The engine's label repairs: for each fence the inventory infers a language for, one that writes the language
    into the fence line, at its position, citing the fence's ``missing_language`` finding, with the evidence as its
    reason. A fence line that holds more than its fence, or a repair its kind's rule refuses, gives none."""

    from .inventory import PARSED, source_bytes
    from .proposal import position, unit_text
    from .verify import FENCE, repair_problem

    missing = {(item["path"], item["offset"]): item["id"] for item in findings if item["code"] == "missing_language"}
    found = []
    for source in inventory["sources"]:
        if source["role"] not in PARSED:
            continue
        raw = source_bytes(source)
        for unit in source["units"]:
            text = None
            for item in unit["code"]:
                inferred = item.get("inferred")
                key = (source["path"], item["start"])
                if not inferred or key not in missing:
                    continue
                text = unit_text(raw, unit) if text is None else text
                at = position(raw, unit, item["start"])
                end = text.find("\n", at)
                before = text[at:] if end < 0 else text[at:end]
                fence = FENCE.match(before)
                if not fence or before[fence.end():].strip():
                    continue
                language = inferred["language"]
                why = WHY[inferred["rule"]].format(evidence=inferred["evidence"])
                reads = ("its parser reads the code" if item["class"] != "unparsed"
                         else "the damage found in it explains what its parser refuses")
                repair = {"unit": unit["id"], "kind": "label", "before": before, "after": before.rstrip() + language,
                          "parts": None, "evidence": [missing[key]], "at": at,
                          "reason": f"The fence names no language. {why} As {language}, {reads}."}
                if repair_problem(text, repair) is None:
                    found.append(repair)
    return found
