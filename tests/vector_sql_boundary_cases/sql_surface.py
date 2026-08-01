"""AST model of the ``table_write`` SQL surface: what reaches it, and where each string came from.

D-02 states the admissibility of ``table_write`` as a testable condition rather than a preference:

    ``table_write`` is admissible as the compound-mutation primitive only while every statement it
    carries is a constant SQL template declared in ``kaizen_components/`` source with all variable
    data passed as bound parameters. The test is mechanical: no call site may pass a ``sql`` string
    built from any value that is not a literal in the module's own source.

This module is the mechanism. It is deliberately an AST sweep and not a grep: the population it has
to judge is 37 bare literals, 18 f-strings, and 3 names, and the only thing separating a legitimate
f-string (``f"code_vector_{scope}_profiles"`` where ``scope`` ranges over a literal tuple) from an
injection (``f"... WHERE id={row[0]}"``) is where the interpolated value came from. A text search
cannot see that; a constant-propagation pass over the syntax tree can.

What counts as literal is decided by :func:`sql_verdicts` through a small abstract interpreter:

* a string constant is literal;
* an f-string is literal when every interpolated fragment is;
* a name is literal when every binding that reaches it is -- module constants, local assignments,
  ``for`` and comprehension targets over literal iterables (including per-position unpacking of a
  tuple target), and parameters of module-private helpers whose complete call set can be proven;
* a placeholder run -- ``",".join("?" for _ in chunk)`` -- is literal, because it is built from a
  chunk LENGTH and never from the data in it. Task 5.4's ``maintenance.py`` does exactly this and is
  correct. A run built from data would fail, because the generator's element would not be ``"?"``.

Everything else is refused, including the shapes that cannot be judged. A name whose bindings the
interpreter cannot resolve is reported as unproven rather than assumed safe: a boundary test that
fails open is the docstring it was written to replace.

The sweep root is ``kaizen_components/``. Test call sites are out of scope by construction -- the
boundary is about what production ships, and a fixture that hands a helper a hostile string is
exercising the helper, not shipping it.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

# ``statement`` and ``assertion`` are ``vector_store``'s batch-entry constructors; a raw dict with a
# ``sql`` or ``assert`` key is the same entry written out by hand. Both forms reach ``_table_write``.
ENTRY_CONSTRUCTORS = ("statement", "assertion")
ENTRY_KEYS = ("sql", "assert")
BATCH_OP = "table_write"

# The one module exempt from entry discovery: it DEFINES the constructors, so its ``{"sql": sql}``
# dicts are the wire form itself rather than a call site. ``exemption_is_sound`` proves the
# exemption still names the definitions, so it cannot be quietly repointed at a caller.
CONSTRUCTOR_MODULE = "vector_store.py"

_MAX_DEPTH = 24


# --------------------------------------------------------------------------------------------
# scopes and bindings
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Binding:
    """One way a name can acquire a value.

    ``kind`` is ``value`` (bound to ``expr``), ``element`` (bound to an element of the iterable
    ``expr``, reached through ``path`` for a tuple target), ``param`` (a function parameter, resolved
    against the function's complete call set), or ``opaque`` (a shape this model does not follow).
    """

    kind: str
    expr: Any = None
    scope: Any = None
    path: tuple[int, ...] = ()
    function: Any = None
    name: str = ""


class Scope:
    """A module, function, or comprehension namespace with its name bindings and its parent."""

    def __init__(self, module: "ModuleInfo", node: ast.AST, parent: "Scope | None") -> None:
        self.module = module
        self.node = node
        self.parent = parent
        self.bindings: dict[str, list[Binding]] = {}

    def bind(self, name: str, binding: Binding) -> None:
        self.bindings.setdefault(name, []).append(binding)

    def lookup(self, name: str) -> list[Binding] | None:
        scope: Scope | None = self
        while scope is not None:
            if name in scope.bindings:
                return scope.bindings[name]
            scope = scope.parent
        return None


def _bind_target(scope: Scope, target: ast.AST, make: Any, path: tuple[int, ...] = ()) -> None:
    """Bind an assignment/loop target, following tuple and list unpacking by position."""

    if isinstance(target, ast.Name):
        scope.bind(target.id, make(path))
    elif isinstance(target, (ast.Tuple, ast.List)):
        for index, element in enumerate(target.elts):
            if isinstance(element, ast.Starred):
                _bind_target(scope, element.value, lambda _p: Binding("opaque"))
            else:
                _bind_target(scope, element, make, path + (index,))
    elif isinstance(target, (ast.Attribute, ast.Subscript)):
        pass  # not a bare name; never resolvable as a module-source literal
    else:
        pass


class ModuleInfo:
    """One parsed source file plus its scope tree and a node -> scope index."""

    def __init__(self, relative: str, source: str) -> None:
        self.relative = relative
        self.source = source
        self.tree = ast.parse(source)
        self.scopes: dict[int, Scope] = {}
        self.root_scope = Scope(self, self.tree, None)
        self.functions: dict[str, ast.AST] = {}
        self._build(self.tree, self.root_scope)

    # -- construction --------------------------------------------------------------------

    def _build(self, node: ast.AST, scope: Scope) -> None:
        self.scopes[id(node)] = scope
        child = scope
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            child = Scope(self, node, scope)
            arguments = node.args
            for parameter in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs):
                child.bind(parameter.arg, Binding("param", function=node, name=parameter.arg))
            for parameter in (arguments.vararg, arguments.kwarg):
                if parameter is not None:
                    child.bind(parameter.arg, Binding("opaque"))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and scope is self.root_scope:
                self.functions[node.name] = node
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            child = Scope(self, node, scope)
            for generator in node.generators:
                _bind_target(
                    child, generator.target,
                    lambda path, iterable=generator.iter, holder=scope:
                        Binding("element", expr=iterable, scope=holder, path=path),
                )
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
            self._bind_assignment(node, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            _bind_target(
                scope, node.target,
                lambda path, iterable=node.iter, holder=scope:
                    Binding("element", expr=iterable, scope=holder, path=path),
            )
        elif isinstance(node, ast.withitem):
            if node.optional_vars is not None:
                _bind_target(scope, node.optional_vars, lambda _p: Binding("opaque"))
        elif isinstance(node, ast.ExceptHandler) and node.name:
            scope.bind(node.name, Binding("opaque"))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                scope.bind((alias.asname or alias.name).split(".")[0], Binding("opaque"))
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                scope.bind(name, Binding("opaque"))
        for field_node in ast.iter_child_nodes(node):
            self._build(field_node, child)

    def _bind_assignment(self, node: ast.AST, scope: Scope) -> None:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                _bind_target(
                    scope, target,
                    lambda path, value=node.value, holder=scope:
                        Binding("value", expr=value, scope=holder)
                        if not path else
                        Binding("element", expr=ast.Tuple(elts=[value], ctx=ast.Load()),
                                scope=holder, path=path),
                )
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            _bind_target(scope, node.target,
                         lambda _p, value=node.value, holder=scope:
                             Binding("value", expr=value, scope=holder))
        elif isinstance(node, ast.NamedExpr):
            _bind_target(scope, node.target,
                         lambda _p, value=node.value, holder=scope:
                             Binding("value", expr=value, scope=holder))
        elif isinstance(node, ast.AugAssign):
            _bind_target(scope, node.target, lambda _p: Binding("opaque"))

    # -- queries -------------------------------------------------------------------------

    def scope_of(self, node: ast.AST) -> Scope:
        return self.scopes.get(id(node), self.root_scope)

    def symbol_at(self, lineno: int) -> str:
        owner = "<module>"
        best = -1
        for node in ast.walk(self.tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            end = node.end_lineno or node.lineno
            if node.lineno <= lineno <= end and node.lineno > best:
                best, owner = node.lineno, node.name
        return owner


class Package:
    """A set of parsed modules judged as one sweep unit."""

    def __init__(self, modules: list[ModuleInfo]) -> None:
        self.modules = modules
        self.by_relative = {module.relative: module for module in modules}

    @classmethod
    def at(cls, root: Path) -> "Package":
        """Every ``*.py`` under ``root``, parsed once. ``root`` may be a scratch copy."""

        return cls([
            ModuleInfo(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"))
            for path in sorted(Path(root).rglob("*.py"))
            if "__pycache__" not in path.parts
        ])

    @classmethod
    def from_sources(cls, sources: dict[str, str]) -> "Package":
        """A synthetic package, so a probe can be judged without writing a file anywhere."""

        return cls([ModuleInfo(name, source) for name, source in sorted(sources.items())])


# --------------------------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------------------------


@dataclass
class SqlSite:
    """One SQL expression that reaches ``table_write``, with the scope it was written in."""

    module: str
    symbol: str
    lineno: int
    kind: str          # "statement" | "assertion" | "sql" | "assert"
    expr: Any
    scope: Scope
    info: ModuleInfo

    @property
    def location(self) -> str:
        return f"{self.module}:{self.lineno}"


def _call_label(node: ast.Call) -> str:
    function = node.func
    return function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")


def sql_sites(package: Package) -> list[SqlSite]:
    """Every batch-entry SQL expression in the package, constructor calls and raw dicts alike."""

    found: list[SqlSite] = []
    for module in package.modules:
        if module.relative == CONSTRUCTOR_MODULE:
            continue
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Call) and _call_label(node) in ENTRY_CONSTRUCTORS:
                expr = node.args[0] if node.args else _keyword(node, "sql")
                if expr is not None:
                    found.append(SqlSite(module.relative, module.symbol_at(node.lineno),
                                         node.lineno, _call_label(node), expr,
                                         module.scope_of(expr), module))
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value in ENTRY_KEYS:
                        found.append(SqlSite(module.relative, module.symbol_at(node.lineno),
                                             getattr(value, "lineno", node.lineno), key.value,
                                             value, module.scope_of(value), module))
    return sorted(found, key=lambda site: (site.module, site.lineno, site.kind))


def _keyword(node: ast.Call, name: str) -> Any:
    for keyword in node.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def batch_call_sites(package: Package) -> list[tuple[str, str, int]]:
    """Every ``table_write`` call in the package as ``(module, symbol, line)``, definition excluded."""

    found: list[tuple[str, str, int]] = []
    for module in package.modules:
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Call) and _call_label(node) == BATCH_OP:
                found.append((module.relative, module.symbol_at(node.lineno), node.lineno))
    return sorted(found)


def surface_is_defined(package: Package) -> bool:
    """True while ``vector_store`` still defines ``table_write`` as a callable client seam."""

    module = package.by_relative.get(CONSTRUCTOR_MODULE)
    if module is None:
        return False
    return BATCH_OP in module.functions


def exemption_is_sound(package: Package) -> bool:
    """The exempt module must be the one that DEFINES the constructors, not merely a caller."""

    module = package.by_relative.get(CONSTRUCTOR_MODULE)
    if module is None:
        return False
    return all(name in module.functions for name in ENTRY_CONSTRUCTORS)


# --------------------------------------------------------------------------------------------
# the literal judgement
# --------------------------------------------------------------------------------------------


@dataclass
class Verdict:
    site: SqlSite
    literal: bool
    reason: str = ""

    def __str__(self) -> str:
        return f"{self.site.location} ({self.site.symbol}) {self.reason}"


class _Judge:
    """Constant propagation over the shapes a SQL template can legitimately be written in."""

    def __init__(self, package: Package) -> None:
        self.package = package
        self._call_sets: dict[tuple[str, str], list[tuple[Any, Scope]] | None] = {}

    # -- entry point ---------------------------------------------------------------------

    def sql(self, expr: Any, scope: Scope, depth: int = 0) -> str:
        """Empty string when the whole SQL string is module-source literal; else the reason."""

        if depth > _MAX_DEPTH:
            return "SQL expression nests deeper than the sweep follows"
        if isinstance(expr, ast.Constant):
            if isinstance(expr.value, str):
                return ""
            return f"SQL is a non-string constant ({expr.value!r})"
        if isinstance(expr, ast.JoinedStr):
            for part in expr.values:
                if isinstance(part, ast.FormattedValue):
                    reason = self.fragment(part.value, scope, depth + 1)
                    if reason:
                        return f"f-string interpolates {ast.unparse(part.value)!r}: {reason}"
                elif not isinstance(part, ast.Constant):
                    return "f-string carries a part the sweep cannot read"
            return ""
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
            return self.sql(expr.left, scope, depth + 1) or self.sql(expr.right, scope, depth + 1)
        if isinstance(expr, ast.Name):
            return self._by_name(expr, scope, depth, self.sql)
        return f"SQL is built by {type(expr).__name__} ({ast.unparse(expr)[:80]!r}), not a literal template"

    def fragment(self, expr: Any, scope: Scope, depth: int = 0) -> str:
        """Empty string when an INTERPOLATED value is module-source literal; else the reason."""

        if depth > _MAX_DEPTH:
            return "interpolated value nests deeper than the sweep follows"
        if isinstance(expr, ast.Constant):
            return "" if isinstance(expr.value, (str, int)) else "interpolates a non-literal constant"
        if isinstance(expr, ast.JoinedStr):
            return self.sql(expr, scope, depth + 1)
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
            return (self.fragment(expr.left, scope, depth + 1)
                    or self.fragment(expr.right, scope, depth + 1))
        if self._is_placeholder_run(expr):
            return ""
        if isinstance(expr, ast.Name):
            return self._by_name(expr, scope, depth, self.fragment)
        return f"value is {type(expr).__name__}, which is not a literal in the module's own source"

    # -- placeholder runs ----------------------------------------------------------------

    @staticmethod
    def _is_placeholder_run(expr: Any) -> bool:
        """``",".join("?" for _ in chunk)`` -- a run whose LENGTH, never whose data, comes from input.

        The element must be the bare ``"?"`` constant. ``",".join(str(v) for v in rows)`` fails here,
        which is the distinction the boundary exists to make.
        """

        if not (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
                and expr.func.attr == "join" and len(expr.args) == 1):
            return False
        separator = expr.func.value
        if not (isinstance(separator, ast.Constant) and isinstance(separator.value, str)):
            return False
        argument = expr.args[0]
        if isinstance(argument, (ast.GeneratorExp, ast.ListComp)):
            element = argument.elt
            return isinstance(element, ast.Constant) and element.value == "?"
        if isinstance(argument, ast.BinOp) and isinstance(argument.op, ast.Mult):
            for side in (argument.left, argument.right):
                if isinstance(side, ast.List) and len(side.elts) == 1:
                    only = side.elts[0]
                    return isinstance(only, ast.Constant) and only.value == "?"
        return False

    # -- names ---------------------------------------------------------------------------

    def _by_name(self, expr: ast.Name, scope: Scope, depth: int, judge: Any) -> str:
        bindings = scope.lookup(expr.id)
        if not bindings:
            return f"{expr.id!r} has no binding the sweep can see"
        for binding in bindings:
            reason = self._binding(expr.id, binding, depth + 1, judge)
            if reason:
                return reason
        return ""

    def _binding(self, name: str, binding: Binding, depth: int, judge: Any) -> str:
        if depth > _MAX_DEPTH:
            return f"{name!r} resolves deeper than the sweep follows"
        if binding.kind == "opaque":
            return f"{name!r} is bound by a construction the sweep does not model"
        if binding.kind == "value":
            return judge(binding.expr, binding.scope, depth)
        if binding.kind == "element":
            values = self.elements(binding.expr, binding.scope, binding.path, depth)
            if values is None:
                return f"{name!r} iterates {ast.unparse(binding.expr)[:60]!r}, whose elements are not literal"
            if not values:
                return f"{name!r} iterates an empty literal; nothing proves its value"
            for element, element_scope in values:
                reason = judge(element, element_scope, depth + 1)
                if reason:
                    return reason
            return ""
        if binding.kind == "param":
            values = self.parameter_values(binding.function, binding.name)
            if values is None:
                return (f"{name!r} is a parameter of {getattr(binding.function, 'name', '?')!r} whose "
                        "complete call set cannot be proven from this package")
            if not values:
                return f"{name!r} is a parameter with no call site the sweep can see"
            for argument, call_scope in values:
                reason = judge(argument, call_scope, depth + 1)
                if reason:
                    return reason
            return ""
        return f"{name!r} has an unmodelled binding kind {binding.kind!r}"

    # -- iterables -----------------------------------------------------------------------

    def elements(self, expr: Any, scope: Scope, path: tuple[int, ...],
                 depth: int) -> list[tuple[Any, Scope]] | None:
        """The literal elements of ``expr``, indexed by ``path`` for a tuple target; None if unknown."""

        if depth > _MAX_DEPTH:
            return None
        iterated = self._iterate(expr, scope, depth)
        if iterated is None:
            return None
        collected: list[tuple[Any, Scope]] = []
        for element, element_scope in iterated:
            resolved = self._index(element, element_scope, path, depth)
            if resolved is None:
                return None
            collected.append(resolved)
        return collected

    def _iterate(self, expr: Any, scope: Scope, depth: int) -> list[tuple[Any, Scope]] | None:
        if depth > _MAX_DEPTH:
            return None
        if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
            return [(element, scope) for element in expr.elts
                    if not isinstance(element, ast.Starred)]
        if isinstance(expr, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
            return [(expr.elt, scope.module.scope_of(expr.elt))]
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) \
                and expr.func.id in ("tuple", "list", "set", "sorted", "frozenset") \
                and len(expr.args) == 1:
            return self._iterate(expr.args[0], scope, depth + 1)
        if isinstance(expr, ast.Name):
            bindings = scope.lookup(expr.id)
            if not bindings:
                return None
            collected: list[tuple[Any, Scope]] = []
            for binding in bindings:
                if binding.kind != "value":
                    return None
                nested = self._iterate(binding.expr, binding.scope, depth + 1)
                if nested is None:
                    return None
                collected.extend(nested)
            return collected
        return None

    def _index(self, element: Any, scope: Scope, path: tuple[int, ...],
               depth: int) -> tuple[Any, Scope] | None:
        for step in path:
            if isinstance(element, ast.Name):
                bindings = scope.lookup(element.id)
                if not bindings or len(bindings) != 1 or bindings[0].kind != "value":
                    return None
                element, scope = bindings[0].expr, bindings[0].scope
            if not isinstance(element, (ast.Tuple, ast.List)) or step >= len(element.elts):
                return None
            element = element.elts[step]
        return element, scope

    # -- parameters ----------------------------------------------------------------------

    def parameter_values(self, function: Any, name: str) -> list[tuple[Any, Scope]] | None:
        """Every argument the package passes for ``name``; None when the call set is unprovable.

        A parameter is only as literal as its callers, so the complete call set has to be provable.
        It is refused -- not assumed -- when the function is nested, decorated, referenced outside its
        defining module, used as a value rather than called, or reached through a splat.
        """

        owner = self._owning_module(function)
        if owner is None or not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        key = (owner.relative, function.name)
        if key not in self._call_sets:
            self._call_sets[key] = self._collect_calls(owner, function)
        calls = self._call_sets[key]
        if calls is None:
            return None
        arguments = function.args
        positional = [*arguments.posonlyargs, *arguments.args]
        index = next((i for i, argument in enumerate(positional) if argument.arg == name), None)
        keyword_only = {argument.arg for argument in arguments.kwonlyargs}
        values: list[tuple[Any, Scope]] = []
        for call, scope in calls:
            supplied = _keyword(call, name)
            if supplied is not None:
                values.append((supplied, scope))
                continue
            if index is not None and index < len(call.args):
                values.append((call.args[index], scope))
                continue
            default = self._default_for(function, name, index, keyword_only)
            if default is None:
                return None
            values.append((default, owner.root_scope))
        return values

    @staticmethod
    def _default_for(function: Any, name: str, index: int | None,
                     keyword_only: set[str]) -> Any:
        arguments = function.args
        if name in keyword_only:
            for argument, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
                if argument.arg == name:
                    return default
            return None
        if index is None:
            return None
        positional = [*arguments.posonlyargs, *arguments.args]
        offset = index - (len(positional) - len(arguments.defaults))
        return arguments.defaults[offset] if 0 <= offset < len(arguments.defaults) else None

    def _owning_module(self, function: Any) -> ModuleInfo | None:
        for module in self.package.modules:
            if module.functions.get(getattr(function, "name", "")) is function:
                return module
        return None

    def _collect_calls(self, owner: ModuleInfo, function: Any) -> list[tuple[Any, Scope]] | None:
        if function.decorator_list:
            return None
        name = function.name
        calls: list[tuple[Any, Scope]] = []
        for module in self.package.modules:
            if name not in module.source:
                continue
            for node in ast.walk(module.tree):
                if isinstance(node, ast.Attribute) and node.attr == name:
                    return None
                if isinstance(node, (ast.ImportFrom, ast.Import)):
                    if any(alias.name == name for alias in node.names):
                        return None
                if not isinstance(node, ast.Name) or node.id != name:
                    continue
                if module is not owner:
                    return None
                parent = self._parent_call(module, node)
                if parent is None:
                    return None
                if any(isinstance(argument, ast.Starred) for argument in parent.args) \
                        or any(keyword.arg is None for keyword in parent.keywords):
                    return None
                calls.append((parent, module.scope_of(parent)))
        return calls

    @staticmethod
    def _parent_call(module: ModuleInfo, reference: ast.Name) -> ast.Call | None:
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Call) and node.func is reference:
                return node
        return None


def sql_verdicts(package: Package) -> list[Verdict]:
    """Judge every discovered SQL expression in ``package`` against the D-02 boundary."""

    judge = _Judge(package)
    return [
        Verdict(site, not reason, reason)
        for site in sql_sites(package)
        for reason in (judge.sql(site.expr, site.scope),)
    ]


def refusals_for(source: str, *, name: str = "probe.py") -> list[Verdict]:
    """Judge one synthetic module. The probe used to prove the sweep can still fail."""

    return [verdict for verdict in sql_verdicts(Package.from_sources({name: source}))
            if not verdict.literal]


# --------------------------------------------------------------------------------------------
# the removal ledger
# --------------------------------------------------------------------------------------------


def defines(package: Package, module_relative: str, symbol: str) -> bool:
    """Whether ``module_relative`` still defines ``symbol`` as a function or a class."""

    module = package.by_relative.get(module_relative)
    if module is None:
        return False
    for node in module.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and node.name == symbol:
            return True
    return False


def _prose_strings(tree: ast.AST) -> set[int]:
    """Ids of string constants used as a bare statement -- docstrings and asides, never references."""

    return {
        id(node.value) for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }


def name_references(root: Path, name: str, *, exempt: frozenset[Path] = frozenset()) -> list[str]:
    """``module:line`` of every live reference to ``name``: attribute, bare name, or non-prose string.

    Prose is excluded and live strings are not, for the reason CLAUDE F-09 recorded: a retired symbol
    hides in ``getattr(obj, "name")`` and in embedded subprocess scripts, which a bare attribute walk
    misses, while a module docstring that merely NAMES the symbol is not a reference at all.
    """

    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path.resolve() in exempt:
            continue
        text = path.read_text(encoding="utf-8")
        if name not in text:
            continue
        tree = ast.parse(text)
        prose = _prose_strings(tree)
        relative = path.relative_to(root).as_posix()
        seen: set[int] = set()
        for node in ast.walk(tree):
            hit = (
                (isinstance(node, ast.Attribute) and node.attr == name)
                or (isinstance(node, ast.Name) and node.id == name)
                or (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and name in node.value and id(node) not in prose)
            )
            if hit and node.lineno not in seen:
                seen.add(node.lineno)
                found.append(f"{relative}:{node.lineno}")
    return found


def consumer_sites(package: Package, names: tuple[str, ...],
                   *, exempt: str = CONSTRUCTOR_MODULE) -> dict[tuple[str, str, str], int]:
    """``(module, symbol, name) -> occurrences`` for every production use of a retiring seam."""

    census: dict[tuple[str, str, str], int] = {}
    for module in package.modules:
        if module.relative == exempt:
            continue
        for node in ast.walk(module.tree):
            label = ""
            if isinstance(node, ast.Attribute):
                label = node.attr
            elif isinstance(node, ast.Name):
                label = node.id
            if label in names:
                key = (module.relative, module.symbol_at(node.lineno), label)
                census[key] = census.get(key, 0) + 1
    return census


# The seams D-02 step 5 removes, each mapped to every name that reaches it. ``ShardConn`` is not
# reached by its own name anywhere outside ``vector_store``: callers hold it through ``shard_conn``
# and ``shard_read``, so a ledger that watched the class name alone would report zero today and
# would still report zero on the day a new caller appeared.
RETIRING_SEAMS: dict[str, tuple[str, ...]] = {
    "shard_write_tx": ("shard_write_tx",),
    "ShardConn": ("ShardConn", "shard_conn", "shard_read"),
}


# --------------------------------------------------------------------------------------------
# findings -- the assertions themselves, so the same code the test runs can be mutation-proved
# --------------------------------------------------------------------------------------------


def boundary_findings(package: Package) -> list[str]:
    """Every SQL expression reaching ``table_write`` that is not a module-source literal."""

    return [str(verdict) for verdict in sql_verdicts(package) if not verdict.literal]


def vacuity_findings(package: Package, declared_modules: frozenset[str]) -> list[str]:
    """Reasons this sweep's silence would be meaningless rather than clean.

    Stage 6 migrates these call sites to typed ops and eventually removes ``vector/table-write`` as a
    protocol op, so "found nothing" is a legitimate END state and an illegitimate INTERMEDIATE one.
    The two are told apart by the surface itself: while ``vector_store`` still defines ``table_write``
    there must be callers and the sweep must be able to read a statement out of every module that
    calls it; once the definition is gone, nothing may still be calling it.
    """

    findings: list[str] = []
    entries = sql_sites(package)
    calls = batch_call_sites(package)
    if not surface_is_defined(package):
        findings += [f"{module}:{line} still calls the removed {BATCH_OP}" for module, _s, line in calls]
        findings += [f"{site.location} still builds a batch entry for the removed {BATCH_OP}"
                     for site in entries]
        return findings
    if not exemption_is_sound(package):
        findings.append(f"{CONSTRUCTOR_MODULE} no longer defines {ENTRY_CONSTRUCTORS}; "
                        "the discovery exemption would hide a caller")
    if not calls:
        findings.append(f"{BATCH_OP} is still defined but no call site was found; discovery is blind")
    if not entries:
        findings.append(f"{BATCH_OP} is still defined but no batch entry was found; discovery is blind")
    for module in sorted({module for module, _symbol, _line in calls}):
        if not any(site.module == module for site in entries):
            findings.append(f"{module} calls {BATCH_OP} but the sweep reads no statement out of it")
    for module in sorted({site.module for site in entries} - set(declared_modules)):
        findings.append(f"{module} joined the {BATCH_OP} surface without being declared")
    return findings


def ledger_findings(package: Package,
                    declared: dict[str, dict[tuple[str, str, str], int]]) -> list[str]:
    """The D-02 removal ledger: a retiring seam may lose consumers, never gain one.

    While the definition stands, the census may only shrink against the declaration -- which is the
    approach to the zero-call-site proof V-04 requires. The moment ``vector_store`` stops defining
    the symbol, the same call becomes a strict zero-reference assertion.
    """

    findings: list[str] = []
    for symbol, names in sorted(RETIRING_SEAMS.items()):
        census = consumer_sites(package, names)
        allowed = declared.get(symbol, {})
        if not defines(package, CONSTRUCTOR_MODULE, symbol):
            findings += [f"{symbol} is removed but {module}:{owner} still names {name} ({count}x)"
                         for (module, owner, name), count in sorted(census.items())]
            continue
        for key, count in sorted(census.items()):
            module, owner, name = key
            if key not in allowed:
                findings.append(f"{module}:{owner} is an undeclared consumer of the retiring "
                                f"{symbol} seam via {name}")
            elif count > allowed[key]:
                findings.append(f"{module}:{owner} grew from {allowed[key]} to {count} uses of "
                                f"{name}; the {symbol} seam may only shrink")
    return findings
