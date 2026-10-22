"""Lexical scopes of one Python module: every binding of every name in every scope with its line and what it binds, so
that a name at a call site resolves by Python's own rules, the local scope, the enclosing function scopes, the module,
then the builtins, where a class body binds names for itself only and never for the functions inside it."""
import ast
import builtins

BUILTIN_NAMES = frozenset(dir(builtins))
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


class Binding:
    """One binding of a name: kind is def, class, import_module, import_member, param, assign, for, with, except, match
    or walrus; target is the symbol id of a def or class, the module name of an import or (module, member) of a member
    import; node retains its source expression for alias and binding resolution."""
    __slots__ = ("kind", "line", "target", "node", "first_param")

    def __init__(self, kind, line, target=None, node=None, first_param=False):
        self.kind = kind
        self.line = line
        self.target = target
        self.node = node
        self.first_param = first_param


class Scope:
    __slots__ = ("kind", "node", "parent", "symbol", "class_symbol", "bindings", "globals", "nonlocals", "star_imports", "line")

    def __init__(self, kind, node, parent, symbol, class_symbol):
        self.kind = kind
        self.node = node
        self.parent = parent
        self.symbol = symbol
        self.class_symbol = class_symbol
        self.bindings = {}
        self.globals = set()
        self.nonlocals = set()
        self.star_imports = []
        self.line = getattr(node, "lineno", 0)

    def bind(self, name, binding):
        self.bindings.setdefault(name, []).append(binding)

    def function_scope(self):
        """The nearest enclosing function scope, or None at module level; comprehensions and lambdas count as the
        function they sit in for the purpose of an instance name."""
        scope = self
        while scope is not None and scope.kind in ("comprehension", "lambda"):
            scope = scope.parent
        return scope if scope is not None and scope.kind == "function" else None


class ModuleScopes:
    """The scope tree of one parsed module with call sites and base-class expressions, each tagged with its scope."""

    def __init__(self, path, tree, symbol_of):
        self.path = path
        self.module = Scope("module", tree, None, path, None)
        self.scopes = [self.module]
        self.calls = []
        self.bases = []
        self.symbol_of = symbol_of
        self.walk_body(tree.body, self.module)

    def walk_body(self, statements, scope):
        for statement in statements:
            self.walk(statement, scope)

    def walk(self, node, scope):
        """Visit one node in a scope, opening a child scope for a definition, a lambda or a comprehension."""
        if isinstance(node, FUNCTIONS):
            self.definition(node, scope, "function")
        elif isinstance(node, ast.ClassDef):
            self.definition(node, scope, "class")
        elif isinstance(node, ast.Lambda):
            child = Scope("lambda", node, scope, scope.symbol, scope.class_symbol)
            self.scopes.append(child)
            self.parameters(node.args, child, scope, False)
            self.walk(node.body, child)
        elif isinstance(node, COMPREHENSIONS):
            self.comprehension(node, scope)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    scope.bind(alias.asname, Binding("import_module", node.lineno, alias.name))
                else:
                    scope.bind(alias.name.split(".")[0], Binding("import_module", node.lineno, alias.name.split(".")[0], node=alias.name))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    scope.star_imports.append((node.level, node.module or ""))
                else:
                    scope.bind(alias.asname or alias.name, Binding("import_member", node.lineno, (node.level, node.module or "", alias.name)))
        elif isinstance(node, ast.Global):
            scope.globals.update(node.names)
        elif isinstance(node, ast.Nonlocal):
            scope.nonlocals.update(node.names)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                self.bind_target(target, scope, "assign", node.lineno, node.value)
            self.walk_children(node, scope)
        elif isinstance(node, ast.NamedExpr):
            holder = scope
            while holder.kind == "comprehension":
                holder = holder.parent
            holder.bind(node.target.id, Binding("walrus", node.lineno, node=node.value))
            self.walk(node.value, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self.bind_target(node.target, scope, "for", node.lineno, node.iter)
            self.walk_children(node, scope)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    self.bind_target(item.optional_vars, scope, "with", node.lineno, item.context_expr)
            self.walk_children(node, scope)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                scope.bind(node.name, Binding("except", node.lineno))
            self.walk_children(node, scope)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)):
            if node.name:
                scope.bind(node.name, Binding("match", node.lineno))
            self.walk_children(node, scope)
        elif isinstance(node, ast.MatchMapping):
            if node.rest:
                scope.bind(node.rest, Binding("match", node.lineno))
            self.walk_children(node, scope)
        else:
            if isinstance(node, ast.Call):
                self.calls.append((scope, node))
            self.walk_children(node, scope)

    def walk_children(self, node, scope):
        for child in ast.iter_child_nodes(node):
            self.walk(child, scope)

    def bind_target(self, target, scope, kind, line, value):
        if isinstance(target, ast.Name):
            scope.bind(target.id, Binding(kind, line, node=value))
        elif isinstance(target, (ast.Tuple, ast.List)):
            for position, element in enumerate(target.elts):
                if kind == "for" and value is not None and isinstance(element, ast.Name):
                    scope.bind(element.id, Binding(kind, line, target=(position, value)))
                else:
                    self.bind_target(element, scope, kind, line, None)
        elif isinstance(target, ast.Starred):
            self.bind_target(target.value, scope, kind, line, None)
        else:
            self.walk(target, scope)

    def parameters(self, args, child, outer, is_method):
        """Bind a function's parameters in its own scope; defaults and annotations evaluate in the outer scope. The
        first positional parameter of a method is the instance or class name."""
        positional = args.posonlyargs + args.args
        for index, arg in enumerate(positional):
            child.bind(arg.arg, Binding("param", arg.lineno, node=arg.annotation, first_param=is_method and index == 0))
        for arg in args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]:
            child.bind(arg.arg, Binding("param", arg.lineno, node=arg.annotation))
        for default in args.defaults + [d for d in args.kw_defaults if d is not None]:
            self.walk(default, outer)
        for arg in positional + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]:
            if arg.annotation is not None:
                self.walk(arg.annotation, outer)

    def definition(self, node, scope, kind):
        """A def or class: bound in the enclosing scope; decorators, bases, keywords, defaults, annotations and the
        return annotation evaluate in the enclosing scope; the body in its own."""
        symbol = self.symbol_of(node.name, scope, kind)
        scope.bind(node.name, Binding(kind if kind == "class" else "def", node.lineno, symbol))
        for decorator in node.decorator_list:
            self.walk(decorator, scope)
        if kind == "class":
            child = Scope("class", node, scope, symbol, symbol)
            self.scopes.append(child)
            for base in node.bases:
                self.walk(base, scope)
                self.bases.append((scope, symbol, base))
            for keyword in node.keywords:
                self.walk(keyword.value, scope)
            self.walk_body(node.body, child)
            return
        child = Scope("function", node, scope, symbol, scope.class_symbol if scope.kind == "class" else scope.class_symbol)
        self.scopes.append(child)
        static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in node.decorator_list)
        self.parameters(node.args, child, scope, scope.kind == "class" and not static)
        if node.returns is not None:
            self.walk(node.returns, scope)
        self.walk_body(node.body, child)

    def comprehension(self, node, scope):
        """A comprehension's targets bind in its own scope; the first iterable evaluates outside, the rest inside."""
        child = Scope("comprehension", node, scope, scope.symbol, scope.class_symbol)
        self.scopes.append(child)
        for index, generator in enumerate(node.generators):
            self.walk(generator.iter, scope if index == 0 else child)
            self.bind_target(generator.target, child, "for", node.lineno, generator.iter)
            for condition in generator.ifs:
                self.walk(condition, child)
        if isinstance(node, ast.DictComp):
            self.walk(node.key, child)
            self.walk(node.value, child)
        else:
            self.walk(node.elt, child)


def binding_scope(scope, name):
    """The scope whose bindings a load of name in scope sees: the local scope when it binds the name, else the enclosing
    function scopes with class bodies skipped, else the module; None when no scope binds it. A global declaration
    sends the name to the module, a nonlocal one to the enclosing functions."""
    current = scope
    while current is not None:
        if name in current.globals:
            module = current
            while module.parent is not None:
                module = module.parent
            return module if name in module.bindings else None
        if name in current.bindings and (current.kind != "class" or current is scope) and name not in current.nonlocals:
            return current
        current = current.parent
    return None


def instance_binding(scope, name):
    """Whether name at this scope is the instance or class parameter of the enclosing method: bound as a first
    parameter in the method's own scope or seen through a closure."""
    found = binding_scope(scope, name)
    if found is None or found.kind != "function":
        return None
    bindings = found.bindings[name]
    if any(b.kind == "param" and b.first_param for b in bindings) and all(b.kind == "param" for b in bindings):
        return found.class_symbol
    return None
