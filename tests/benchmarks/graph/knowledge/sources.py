"""Independent Python and Markdown source evidence for bounded graph-navigation checks.

File selection shares the application's declared policy. Definition, heading and caller readers do not use graph extraction
or graph output. Caller evidence covers direct and imported module-level functions; it does not prove dynamic dispatch.
"""
import ast
import posixpath
import re
import unicodedata

from kaizen_components.graph.knowledge import configuration, folder_inputs, inputs

LANGUAGE_EXTENSIONS = frozenset((".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".ps1", ".psm1", ".psd1", ".sh", ".bash", ".cmd", ".bat", ".md",
                                 ".toml", ".json", ".yml", ".yaml", ".html", ".css", ".sql", ".txt"))
CODE_EXTENSIONS = frozenset((".ts", ".tsx", ".js", ".mjs", ".cjs", ".ps1", ".psm1", ".psd1", ".sh", ".bash", ".cmd", ".bat"))
PARSED_LIMIT = 2_000_000
LABEL_LIMIT = 60
HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class InadmissibleCase(ValueError):
    """Independent source evidence cannot establish the declared target."""


class Sources:
    """Current selected files and parsed source, independent of Git availability."""

    def __init__(self, root, source_policy=None):
        self.root = root
        self.source_policy = configuration.source_policy() if source_policy is None else source_policy
        listed = folder_inputs.listing(root, self.source_policy)
        self.subjects = sorted(path for path, mode in listed.items() if mode != inputs.LINK_MODE and extension(path) in LANGUAGE_EXTENSIONS)
        self.present = set(self.subjects)
        parsed = {path for path in self.subjects if (root / path).stat().st_size <= PARSED_LIMIT}
        self.python = sorted(path for path in parsed if path.endswith(".py"))
        self.markdown = sorted(path for path in parsed if path.endswith(".md"))
        self.modules = module_index(self.python)
        self.texts, self.trees = {}, {}
        for path in self.python:
            try:
                self.trees[path] = ast.parse(self.text(path))
            except (SyntaxError, ValueError):
                self.trees[path] = None

    def text(self, path):
        if path not in self.texts:
            self.texts[path] = (self.root / path).read_bytes().decode("utf-8", "replace")
        return self.texts[path]

    def code_files_with_word(self, word):
        """Pattern-language files whose matching symbols this reader cannot independently enumerate."""
        pattern = re.compile(r"(?<![\w$])" + re.escape(word) + r"(?![\w$])")
        return [path for path in self.subjects if extension(path) in CODE_EXTENSIONS and pattern.search(self.text(path))]

    def files_holding_words(self, words):
        """The files in whose own text every word starts a word, both split at anything but letters and digits and
        compared in lower case without accents: the only files whose nodes a full-text match could name."""
        wanted = [folded(word) for word in words]
        found = []
        for path in self.subjects:
            tokens = set(re.findall(r"[^\W_]+", folded(self.text(path))))
            if all(any(token.startswith(word) for token in tokens) for word in wanted):
                found.append(path)
        return found


def folded(text):
    return "".join(char for char in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(char))


def extension(path):
    return posixpath.splitext(path)[1].lower()


def module_index(python_paths):
    """Dotted module name to path for every Python file, a package by its __init__ file."""
    index = {}
    for path in python_paths:
        dotted = path[:-3].replace("/", ".")
        index[dotted[:-9] if dotted.endswith(".__init__") else dotted] = path
    return index


def definitions(path, tree):
    """Every class and function of a parsed module as (symbol, kind, line, label), a nested one named through its enclosing definitions."""
    found = []

    def walk(node, stack):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, DEFINITIONS):
                found.append(("::".join([path, *stack, child.name]), "class" if isinstance(child, ast.ClassDef) else "function", child.lineno, child.name))
                walk(child, stack + [child.name])
            else:
                walk(child, stack)

    if tree is not None:
        walk(tree, [])
    return found


def headings(path, text):
    """The sections of a markdown text as (id, label, line): one per heading outside fenced code, the label cut at the limit."""
    out, ordinal, fenced = [], 0, False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        match = None if fenced else HEADING.match(line)
        if match:
            ordinal += 1
            out.append((f"{path}#{ordinal}", match.group(2)[:LABEL_LIMIT], number))
    return out


def labels(sources):
    """Every label the seed rule can match among the nodes this reader enumerates, each with the ids that carry it: files by
    basename, directories by name, Python definitions and markdown sections."""
    index = {}
    for path in sources.subjects:
        index.setdefault(path.rsplit("/", 1)[-1], set()).add(path)
        parts = path.split("/")
        for depth in range(1, len(parts)):
            index.setdefault(parts[depth - 1], set()).add("/".join(parts[:depth]))
    for path in sources.python:
        for symbol, _, _, label in definitions(path, sources.trees[path]):
            index.setdefault(label, set()).add(symbol)
    for path in sources.markdown:
        for section, label, _ in headings(path, sources.text(path)):
            index.setdefault(label, set()).add(section)
    return index


def module_path(index, level, dotted, from_path):
    """The module a possibly relative dotted name means from a file: (path or None, the absolute dotted name or None)."""
    if level:
        package = from_path.split("/")[:-1]
        if level - 1 > len(package):
            return None, None
        dotted = ".".join(package[:len(package) - (level - 1)] + ([dotted] if dotted else []))
    return index.get(dotted), dotted


def chain(expr):
    """The dotted text of a name or attribute chain, or None."""
    parts = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
    if not isinstance(expr, ast.Name):
        return None
    parts.append(expr.id)
    return ".".join(reversed(parts))


def binds_from(sources, source, node, target_path):
    """Whether one from-import statement in a source file imports from the target module, directly or through one re-exporting module."""
    module, full = module_path(sources.modules, node.level, node.module or "", source)
    if module == target_path:
        return True
    if module is None or full is None:
        return False
    tree = sources.trees.get(module)
    for inner in ast.walk(tree) if tree is not None else ():
        if isinstance(inner, ast.ImportFrom) and module_path(sources.modules, inner.level, inner.module or "", module)[0] == target_path:
            return True
    return False


def aliases(sources, source, target_path, target_dotted, name):
    """(function aliases, module prefixes) bound anywhere in a source file to the target function or to its module."""
    functions, prefixes = set(), set()
    tree = sources.trees.get(source)
    if tree is None:
        return functions, prefixes
    if source == target_path:
        functions.add(name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == target_dotted:
                    prefixes.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                if alias.name == name and binds_from(sources, source, node, target_path):
                    functions.add(bound)
                module, full = module_path(sources.modules, node.level, node.module or "", source)
                if full is not None and sources.modules.get(full + "." + alias.name) == target_path and (module is None or module != target_path):
                    prefixes.add(bound)
    return functions, prefixes


def local_names(node):
    """The parameters and the names a function binds in its own body, outside nested definitions."""
    names = {arg.arg for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs + [a for a in (node.args.vararg, node.args.kwarg) if a]}

    def visit(inner):
        for child in ast.iter_child_nodes(inner):
            if isinstance(child, DEFINITIONS):
                names.add(child.name)
                continue
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                names.add(child.id)
            visit(child)

    visit(node)
    return names


def callers(sources, target):
    """{owner: [lines]} of the definitions, or files at module level, that call the module-level function by a bare name bound to it
    or as an attribute of a prefix bound to its module, and the count of other references to the function these two forms leave
    unclassified: a bare name shadowed in its scope, or a name or attribute used outside call position."""
    path, separator, name = target.partition("::") if isinstance(target, str) else ("", "", "")
    if not separator or not name or "::" in name:
        raise InadmissibleCase("the caller target ID must name one module-level function as path.py::name")
    dotted = next((key for key, value in sources.modules.items() if value == path), None)
    tree = sources.trees.get(path)
    if dotted is None or tree is None:
        raise InadmissibleCase(f"the caller target module is absent or unparsed: {path}")
    if not any(symbol == target and kind == "function" for symbol, kind, _, _ in definitions(path, tree)):
        raise InadmissibleCase(f"the caller target function is absent: {target}")
    found, unclassified = {}, 0
    for source in sources.python:
        functions, prefixes = aliases(sources, source, path, dotted, name)
        if not functions and not prefixes:
            continue
        counted = set()

        def matches(expr, shadowed):
            if isinstance(expr, ast.Name):
                return expr.id in functions and expr.id not in shadowed
            text = chain(expr) if isinstance(expr, ast.Attribute) else None
            return text is not None and any(text == prefix + "." + name for prefix in prefixes) and text.split(".")[0] not in shadowed

        def walk(node, stack, shadowed):
            nonlocal unclassified
            if isinstance(node, DEFINITIONS):
                stack = stack + [node.name]
                shadowed = shadowed | (local_names(node) if not isinstance(node, ast.ClassDef) else set())
            if isinstance(node, ast.Call) and matches(node.func, shadowed):
                found.setdefault("::".join([source, *stack]), []).append(node.lineno)
                counted.add(id(node.func))
            elif isinstance(node, (ast.Name, ast.Attribute)) and id(node) not in counted and matches(node, set()):
                unclassified += 1
                return
            for child in ast.iter_child_nodes(node):
                walk(child, stack, shadowed)

        walk(sources.trees[source], [], set())
    return found, unclassified
