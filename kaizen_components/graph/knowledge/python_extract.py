"""Python source nodes and calls over one revision: parse lexical scopes, preserve class bases for method resolution, and emit call evidence with unresolved reasons and bounded candidate sets."""
import ast

from ...paths import shown_error
from .resolve import Resolver
from .scopes import FUNCTIONS, ModuleScopes

SITE_TEXT = 160
CALLEE_TEXT = 60


def stored_names(node):
    """The identifier names a definition introduces, sorted and space-joined: a function's parameters, the names it binds
    and the attributes it sets on self; a module's or a class's own statements outside any nested definition."""
    names = set()
    if isinstance(node, FUNCTIONS):
        args = node.args
        names.update(arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a])
        roots = [node]
    else:
        roots = [statement for statement in node.body if not isinstance(statement, (ast.ClassDef, *FUNCTIONS))]
    for root in roots:
        for child in ast.walk(root):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                names.add(child.id)
            elif isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Store) and isinstance(child.value, ast.Name) and child.value.id == "self":
                names.add(child.attr)
    return " ".join(sorted(names))


def parse_python(revision, path, blob):
    """Parse one module: its scope tree, its symbol nodes with docstrings and names, and its class members."""
    try:
        tree = ast.parse(blob)
    except (SyntaxError, ValueError) as error:
        revision.failures.append({"path": path, "error": f"{type(error).__name__}: {shown_error(error)[:120]}"})
        return
    revision.set_text(path, ast.get_docstring(tree) or "", stored_names(tree))
    scopes = ModuleScopes(path, tree, lambda name, scope, kind: revision.add_symbol(path, name, kind, scope.symbol))
    revision.module_scopes[path] = scopes
    for scope in scopes.scopes:
        if scope.kind in ("function", "class"):
            revision.set_text(scope.symbol, ast.get_docstring(scope.node) or "", stored_names(scope.node))
            if scope.kind == "class":
                members = revision.members.setdefault(scope.symbol, {})
                for name, bindings in scope.bindings.items():
                    for binding in bindings:
                        if binding.kind in ("def", "class"):
                            members[name] = binding.target
    revision.lines[path] = blob.decode("utf-8", "replace").splitlines()


def site_text(revision, path, line):
    lines = revision.lines.get(path, [])
    text = lines[line - 1].strip() if 0 < line <= len(lines) else ""
    return text[:SITE_TEXT]


def callee_text(expr):
    try:
        text = ast.unparse(expr)
    except Exception:
        text = "?"
    return text[:CALLEE_TEXT]


def resolve_python(revision):
    """Resolve class bases internally, then emit each call with its evidence and resolution status."""
    resolver = Resolver(revision)
    for path, scopes in revision.module_scopes.items():
        for scope, class_symbol, expr in scopes.bases:
            result = resolver.resolve_base(scope, expr)
            revision.class_bases.setdefault(class_symbol, []).append((result, callee_text(expr), resolver.base_kind(scope, expr, result)))
            if result.status == "unresolved":
                continue
            for target in result.targets:
                revision.subclasses.setdefault(target, []).append(class_symbol)
    resolver.bases_complete()
    for path, scopes in revision.module_scopes.items():
        for scope, call in scopes.calls:
            if isinstance(call.func, ast.Name) and call.func.id == "super" and not call.args and not call.keywords:
                continue
            owner = scope.symbol
            line = call.lineno
            result = resolver.resolve_callee(scope, call.func)
            revision.count_call("python", result.status, result.reason, result.rule)
            callee = callee_text(call.func)
            if result.status == "unresolved":
                revision.unresolved_site(owner, "calls", line, callee, result.reason, result.candidates)
                continue
            text = site_text(revision, path, line)
            for target in result.targets:
                revision.add_site(owner, target, "calls", "static", result.status, line, text, result.rule, [t for t in result.targets if t != target], callee,
                                  result.bases, result.truncated)
