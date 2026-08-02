"""AST scope and binding model shared by the vector SQL boundary sweep."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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
