"""Static resolution of Python call and base-class expressions against the repository: a bare name by lexical scope,
a module-level alias through the name it copies and a member import through the re-exports of repository modules,
both under a bound depth and a cycle guard, a name no scope binds through the module's star imports, the last first,
before it is taken for a builtin, an attribute by the module, class or instance its base names, a dotted
chain by the module path it spells, a bare import naming a module beside the importer as a candidate, and a class
member by Python's method resolution order: a memoized C3 linearization of the repository classes, in which a base
that names no repository class is one opaque marker and object is the terminal every order ends in. The first definer
resolves when no marker may come before it; one a marker may precede is a candidate with the marker named, as is one
only a candidate base reaches. Dispatch on an instance takes the first definer in the linearization of the class and
of each repository subclass, super() the next definer after the class in each of them, and a candidate set larger
than the candidate bound or an ancestry deeper than the depth bound is marked truncated. Bases that admit no
consistent order leave the member unresolved. A binding that reaches its own name again adds nothing beside the name's
other bindings and answers as an alias cycle alone. Anything else stays unresolved with the reason recorded. Nothing
infers a type from a value."""
import ast
import sys
from collections.abc import Iterable

from .resolve_bases import Resolution, ResolverBasesPart
from .scopes import BUILTIN_NAMES, binding_scope, instance_binding

REEXPORT_DEPTH = 12
ANCESTOR_DEPTH = 32
STDLIB = frozenset(sys.stdlib_module_names)
MARKER_REASONS = (("depth", "ancestor_depth"), ("unknown", "ancestor_unknown"), ("external", "ancestor_external"))
PUBLIC_NAMES = "public"

REASONS = {
    "builtin": "a builtin",
    "stdlib": "imported from the standard library",
    "third_party": "imported from a module outside the repository",
    "parameter": "a parameter, whose value is not known statically",
    "local": "a local variable, whose value is not known statically",
    "assignment_value": "a module-level assignment whose value is not known statically",
    "rebound": "bound more than once in its scope, to different things",
    "unknown_name": "no binding in any enclosing scope and not a builtin",
    "star_import": "no binding, and a star import that cannot be read may supply it: one of a module outside the repository or above its root, or of a module whose __all__ is not a literal list of names",
    "module_called": "a module used as a callable",
    "attribute_of_unknown": "an attribute of a variable, parameter or instance attribute of unknown type",
    "attribute_of_call": "an attribute of a call result",
    "attribute_of_expression": "an attribute of an expression of unknown type",
    "attribute_chain": "an attribute chain that leaves the module path",
    "member_missing": "not defined in the class or in its repository ancestors",
    "ancestor_external": "possibly inherited from an ancestor outside the repository",
    "ancestor_unknown": "possibly inherited from a base the extractor cannot name, such as a call, a parameter or a subscript",
    "ancestor_depth": "possibly inherited from an ancestor beyond the ancestry depth bound, which was not read",
    "inconsistent_mro": "a class whose bases admit no consistent method resolution order, so Python refuses to create it",
    "external_member": "a member of a module or class outside the repository",
    "reexport_depth": "a re-export chain longer than the bound",
    "reexport_cycle": "a re-export chain that cycles",
    "alias_depth": "a module-level alias chain longer than the bound",
    "alias_cycle": "a module-level alias chain that reaches its own name again, so it binds no definition",
    "submodule_missing": "a module attribute that names no definition or submodule",
    "callee_form": "a callee expression of a form the extractor does not read",
    "base_unresolved": "a base class expression that names no repository class",
    "relative_beyond_root": "a relative import that climbs above the repository",
    "interface_member": "an interface or abstract member, whose implementation the compiler does not name",
    "property_value": "a class property whose value is not known statically",
    "unbound": "a callee the compiler binds to no declaration",
    "dynamic_member": "a member accessed by a computed key",
}


class Marker:
    """One opaque element of a linearization: a base that names no repository class, external when it lies outside the
    repository, whose ancestry then holds no repository class, unknown for a call, a parameter, a subscript or anything
    else the extractor cannot name, or depth for the unread ancestry of a class at the depth bound. owner is the class
    whose base or ancestry it stands for and text the base as spelled."""
    __slots__ = ("kind", "owner", "text")

    def __init__(self, kind, owner, text=""):
        self.kind = kind
        self.owner = owner
        self.text = text


class Definer:
    """A member's first definer in one linearization: its symbol and the class defining it, whether that class is
    reached through bases that resolve alone, the markers that may come before it and whether the depth bound cut
    classes that may; or, with no target, the reason nothing defines it."""
    __slots__ = ("target", "owner", "certain", "markers", "depth", "reason")

    def __init__(self, target=None, owner=None, certain=True, markers=(), depth=False, reason=None):
        self.target = target
        self.owner = owner
        self.certain = certain
        self.markers = list(markers)
        self.depth = depth
        self.reason = reason


class Resolver(ResolverBasesPart):
    """The resolution rules of one revision, reading its scopes, modules, members and class bases."""

    def __init__(self, revision):
        self.revision = revision
        self.bases_complete()

    def bases_complete(self):
        """Forget every order read so far. The extractor calls this once every class's bases are resolved, so an order
        a base expression read while bases were still being resolved is never reused."""
        self.memo = {}

    def module_dotted(self, path):
        name = path[:-3].replace("/", ".")
        return name[:-9] if name.endswith(".__init__") else name

    def module_path(self, level, dotted, from_path):
        """The repository module an import names, or None; a relative import counts from the importing file's package."""
        if level:
            package = from_path.split("/")[:-1]
            if level - 1 > len(package):
                return None
            base = package[:len(package) - (level - 1)]
            dotted = ".".join(base + ([dotted] if dotted else []))
        return self.revision.modules.get(dotted)

    def module_prefix(self, dotted):
        """The longest module prefix of a dotted name and the remaining attribute names."""
        parts = dotted.split(".")
        for cut in range(len(parts), 0, -1):
            path = self.revision.modules.get(".".join(parts[:cut]))
            if path is not None:
                return path, parts[cut:]
        return None, parts

    def sibling_module(self, dotted, from_path):
        """The parsed module a bare import names when it lies beside the importing file, as a script directory on sys.path
        would find it, or None; a binding through it is a candidate because it depends on sys.path at run time."""
        directory = from_path.rsplit("/", 1)[0] if "/" in from_path else ""
        relative = dotted.replace(".", "/")
        for candidate in (relative + ".py", relative + "/__init__.py"):
            path = directory + "/" + candidate if directory else candidate
            if path in self.revision.module_scopes:
                return path
        return None

    @staticmethod
    def external(dotted):
        return "stdlib" if dotted.split(".")[0] in STDLIB else "third_party"

    def resolve_name(self, scope, name, depth=0, seen=None):
        """A bare name loaded in a scope. A module-level alias is followed through the name it copies within the depth
        budget; a binding that reaches a name already being followed is an alias cycle, which adds nothing beside the
        name's other bindings and is the answer only when no other binding remains. A name no scope binds is what the
        module's star imports supply, and a builtin only when none of them may supply it."""
        found = binding_scope(scope, name)
        if found is None:
            supplied = self.star_supply(scope, name, depth, seen)
            if supplied is not None:
                return supplied
            return Resolution.unresolved("builtin" if name in BUILTIN_NAMES else "unknown_name")
        key = (id(found), name)
        if seen is not None and key in seen:
            return Resolution.unresolved("alias_cycle")
        seen = {*(seen or ()), key}
        resolutions = [self.binding_target(b, found, depth, seen) for b in found.bindings[name]]
        return self.merge([r for r in resolutions if r.reason != "alias_cycle"] or resolutions[:1])

    @staticmethod
    def merge(resolutions):
        """Several bindings of one name: one binding, or bindings that agree, resolve; static bindings to different
        targets form a candidate set; a dynamic binding among them leaves the name rebound."""
        if len(resolutions) == 1:
            return resolutions[0]
        statuses = {r.status for r in resolutions}
        targets = sorted({t for r in resolutions if r.status in ("resolved", "candidate") for t in r.targets})
        if statuses <= {"resolved", "candidate"}:
            if len(targets) == 1:
                return Resolution("resolved", targets, rule=resolutions[0].rule)
            return Resolution("candidate", targets, rule="rebound to several definitions")
        if statuses == {"module"} and len({r.targets[0] for r in resolutions}) == 1:
            return resolutions[0]
        externals = [r for r in resolutions if r.status == "unresolved" and r.reason in ("builtin", "stdlib", "third_party")]
        if externals and len(externals) == len(resolutions):
            return externals[0]
        return Resolution.unresolved("rebound", candidates=targets)

    def binding_target(self, binding, scope, depth, seen):
        """What one binding calls to: a def or class symbol, a member import followed through re-exports, a module, a
        module-level alias followed through the name it copies, or a reason."""
        if binding.kind in ("def", "class"):
            return Resolution.resolved(binding.target, "module definition" if scope.kind == "module" else "enclosing definition" if scope.kind != "class" else "class body definition")
        if binding.kind == "import_member":
            level, dotted, member = binding.target
            return self.member_import(level, dotted, member, scope, depth, seen)
        if binding.kind == "import_module":
            path = self.revision.modules.get(binding.target) if binding.node is None else self.revision.modules.get(binding.node.split(".")[0])
            if path is not None:
                return Resolution.module(path)
            return Resolution.unresolved(self.external(binding.target if binding.node is None else binding.node))
        if binding.kind == "param":
            return Resolution.unresolved("parameter")
        if binding.kind in ("assign", "walrus") and isinstance(binding.node, ast.Name) and scope.kind == "module":
            if depth >= REEXPORT_DEPTH:
                return Resolution.unresolved("alias_depth")
            return self.resolve_name(scope, binding.node.id, depth + 1, seen)
        return Resolution.unresolved("assignment_value" if scope.kind == "module" else "local")

    def member_import(self, level, dotted, member, from_scope, depth, seen: Iterable[tuple[str, str]] | None):
        """from module import member: the member's binding in that repository module followed through its own member
        imports, the submodule when the module binds no such name, external otherwise."""
        from_path = self.revision.scope_path(from_scope)
        path = self.module_path(level, dotted, from_path)
        sibling = False
        if path is None and not level:
            submodule = self.revision.modules.get(dotted + "." + member)
            if submodule is not None:
                return Resolution.module(submodule)
            path = self.sibling_module(dotted, from_path)
            sibling = path is not None
        if path is None:
            if level:
                package = from_path.split("/")[:-1]
                return Resolution.unresolved("relative_beyond_root" if level - 1 > len(package) else "third_party")
            return Resolution.unresolved(self.external(dotted))
        if depth >= REEXPORT_DEPTH:
            return Resolution.unresolved("reexport_depth")
        seen = set(seen or ())
        key = (path, member)
        if key in seen:
            return Resolution.unresolved("reexport_cycle")
        seen.add(key)
        result = self.module_member(path, member, depth, seen)
        if result.status == "resolved" and result.rule == "module attribute":
            result.rule = "imported definition"
        if sibling and result.status in ("resolved", "candidate"):
            assert result.rule is not None
            result = Resolution("candidate", result.targets, rule=result.rule + " via sibling module")
        return result

    def module_member(self, path, attribute, depth=0, seen: Iterable[tuple[str, str]] | None = None):
        """A definition or re-export in a repository module by attribute name, its submodule when the module binds no
        such name or only imports the submodule itself, else a reason."""
        scopes = self.revision.module_scopes.get(path)
        submodule = self.revision.modules.get(self.module_dotted(path) + "." + attribute)
        if scopes is None:
            return Resolution.module(submodule) if submodule is not None else Resolution.unresolved("third_party")
        module = scopes.module
        bindings = module.bindings.get(attribute)
        self_import = submodule is not None and bindings and all(b.kind == "import_member" and b.target[0] == 1 and b.target[1] == "" and b.target[2] == attribute for b in bindings)
        if not bindings or self_import:
            if submodule is not None:
                return Resolution.module(submodule)
            supplied = self.star_supply(module, attribute, depth, {*(seen or ()), (path, attribute)})
            return supplied if supplied is not None else Resolution.unresolved("submodule_missing")
        seen = set(seen or ())
        seen.add((path, attribute))
        resolutions = []
        for b in bindings:
            r = self.binding_target(b, module, depth + 1, seen)
            if r.status == "resolved":
                r = Resolution("resolved", r.targets, rule="re-export" if b.kind == "import_member" else "module attribute")
            resolutions.append(r)
        return self.merge(resolutions)

    def star_names(self, path):
        """The names a star import of a repository module binds: the strings of its __all__ when one plain assignment
        binds it to a literal list or tuple of strings and nothing else in the module stores, deletes or reaches into
        __all__; every public name, one with no leading underscore, when nothing in the module binds __all__; None when
        __all__ is bound or changed any other way, so the star import may bind any name."""
        key = ("star names", path)
        if key not in self.memo:
            module = self.revision.module_scopes[path].module
            stores, reached = 0, False
            for node in ast.walk(module.node):
                if isinstance(node, ast.Name) and node.id == "__all__" and not isinstance(node.ctx, ast.Load):
                    stores += 1
                elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.value, ast.Name) and node.value.id == "__all__":
                    reached = True
            bindings = module.bindings.get("__all__", [])
            value = bindings[0].node if len(bindings) == 1 and bindings[0].kind == "assign" and stores == 1 and not reached else None
            names = None
            if not bindings and not stores and not reached:
                names = PUBLIC_NAMES
            elif isinstance(value, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts):
                names = frozenset(e.value for e in value.elts if isinstance(e, ast.Constant))
            self.memo[key] = names
        return self.memo[key]

    def star_binder(self, scope, name, depth=0, visited=None):
        """The module scope whose own binding a star import of scope's module supplies for a name that module does not
        bind, the last star import first, as Python binds them in order: (that scope, None); (None, reason) when a star
        import that may supply the name cannot be read, star_import for one of a module outside the repository or above
        its root or of a module whose __all__ is not a literal, reexport_depth past the depth budget; (None, None) when
        no star import supplies it. A repository module supplies the name when its __all__, or its public names when it
        binds none, include it and it binds the name itself or through its own star imports. visited holds the (module,
        name) pairs this walk and the member imports that led to it have read, which add nothing when met again."""
        visited = set() if visited is None else visited
        while scope.parent is not None:
            scope = scope.parent
        from_path = self.revision.scope_path(scope)
        for level, dotted in reversed(scope.star_imports):
            source = self.module_path(level, dotted, from_path)
            if source is None or source not in self.revision.module_scopes or self.star_names(source) is None:
                return None, "star_import"
            names = self.star_names(source)
            if (name.startswith("_") if names == PUBLIC_NAMES else name not in names) or (source, name) in visited:
                continue
            if depth >= REEXPORT_DEPTH:
                return None, "reexport_depth"
            visited.add((source, name))
            module = self.revision.module_scopes[source].module
            if name in module.bindings:
                return module, None
            binder, reason = self.star_binder(module, name, depth + 1, visited)
            if binder is not None or reason is not None:
                return binder, reason
        return None, None

    def star_supply(self, scope, name, depth=0, seen=None):
        """What the star imports of scope's module bind a name that module does not bind itself to: the supplying
        module's own binding of it, followed as a member import is and relabelled star import when it resolves; the
        reason when a star import that may supply it cannot be read; None when none of them supplies it."""
        visited = set(seen or ())
        binder, reason = self.star_binder(scope, name, depth, visited)
        if binder is None:
            return Resolution.unresolved(reason) if reason else None
        result = self.module_member(self.revision.scope_path(binder), name, depth + 1, visited)
        return Resolution("resolved", result.targets, rule="star import") if result.status == "resolved" else result

    def chain_in_module(self, path, names):
        """Attribute names walked from a module: every name but the last must be a submodule, except that the second to
        last may be a class of the module, whose member the last then names."""
        current = path
        for position, name in enumerate(names[:-1]):
            step = self.module_member(current, name)
            if position == len(names) - 2 and step.status == "resolved" and len(step.targets) == 1 and self.revision.is_class(step.targets[0]):
                return self.instance_member(step.targets[0], names[-1], overrides=False)
            if step.status != "module":
                return Resolution.unresolved("attribute_chain")
            current = step.targets[0]
        return self.module_member(current, names[-1])

    @staticmethod
    def dotted_chain(expr):
        """The names of an attribute chain rooted at a name, or None."""
        names = []
        while isinstance(expr, ast.Attribute):
            names.append(expr.attr)
            expr = expr.value
        if not isinstance(expr, ast.Name):
            return None
        names.append(expr.id)
        return names[::-1]

    def resolve_callee(self, scope, func):
        """A call's callee expression; a module called is unresolved."""
        if isinstance(func, ast.Name):
            result = self.resolve_name(scope, func.id)
        elif isinstance(func, ast.Attribute):
            result = self.resolve_attribute(scope, func)
        else:
            result = Resolution.unresolved("callee_form")
        if result.status == "module":
            return Resolution.unresolved("module_called")
        return result

    def resolve_attribute(self, scope, attr):
        base = attr.value
        if isinstance(base, ast.Call):
            if isinstance(base.func, ast.Name) and base.func.id == "super" and scope.class_symbol is not None and self.super_of_class(scope, base):
                return self.super_member(scope.class_symbol, attr.attr)
            return Resolution.unresolved("attribute_of_call")
        chain = self.dotted_chain(attr)
        if chain is None:
            return Resolution.unresolved("attribute_of_expression")
        head = chain[0]
        instance_class = instance_binding(scope, head)
        if instance_class is not None:
            if len(chain) > 2:
                return Resolution.unresolved("attribute_of_unknown")
            return self.instance_member(instance_class, chain[1], overrides=True)
        found = binding_scope(scope, head)
        if found is None:
            supplied = self.star_supply(scope, head)
            if supplied is None:
                return Resolution.unresolved("builtin" if head in BUILTIN_NAMES else "unknown_name")
            return self.attribute_of(supplied, chain)
        bindings = found.bindings[head]
        if len(bindings) != 1:
            imports = all(b.kind == "import_module" for b in bindings)
            same_alias = imports and len({(b.target, b.node) for b in bindings}) == 1
            same_head = imports and all(b.node is not None for b in bindings) and len({b.target for b in bindings}) == 1
            if not (same_alias or same_head):
                return Resolution.unresolved("rebound")
        binding = bindings[0]
        if binding.kind == "import_module":
            if binding.node is None:
                path, rest = self.module_prefix(binding.target)
                names = rest + chain[1:]
            else:
                path, rest = self.module_prefix(".".join(chain[:-1]))
                names = rest + [chain[-1]]
            if path is None:
                return Resolution.unresolved(self.external(binding.target if binding.node is None else binding.node))
            return self.chain_in_module(path, names)
        if binding.kind == "class":
            return self.instance_member(binding.target, chain[1], overrides=False) if len(chain) == 2 else Resolution.unresolved("attribute_chain")
        if binding.kind == "import_member":
            level, dotted, member = binding.target
            return self.attribute_of(self.member_import(level, dotted, member, found, 0, None), chain)
        if binding.kind == "param":
            return Resolution.unresolved("attribute_of_unknown")
        if binding.kind == "def":
            return Resolution.unresolved("attribute_of_expression")
        return Resolution.unresolved("attribute_of_unknown")

    def attribute_of(self, target, chain):
        """An attribute chain whose head a member import or a star import binds to target: a module is walked on, a
        repository class answers its member, a binding outside the repository is an external member, and anything else
        stays unresolved."""
        if target.status == "module":
            return self.chain_in_module(target.targets[0], chain[1:])
        if target.status in ("resolved", "candidate") and len(target.targets) == 1 and self.revision.is_class(target.targets[0]):
            return self.instance_member(target.targets[0], chain[1], overrides=False) if len(chain) == 2 else Resolution.unresolved("attribute_chain")
        if target.status == "unresolved" and target.reason in ("stdlib", "third_party"):
            return Resolution.unresolved("external_member")
        return Resolution.unresolved("attribute_of_expression" if target.status != "unresolved" else target.reason)

    def super_of_class(self, scope, call):
        """Whether a super() call starts after the enclosing class: no arguments, or two whose first names that class.
        Any other first argument starts elsewhere, which is not read."""
        if not call.args and not call.keywords:
            return True
        if len(call.args) != 2 or call.keywords or not isinstance(call.args[0], ast.Name):
            return False
        named = self.resolve_name(scope, call.args[0].id)
        return named.status == "resolved" and named.targets == [scope.class_symbol]

    def bases_of(self, class_symbol):
        """A class's bases as linearization elements in order, each with whether it is certain: the repository class a
        base resolves to, each class of a candidate base as uncertain, and one marker for a base that names no
        repository class; object is left out as the terminal."""
        key = ("bases", class_symbol)
        if key not in self.memo:
            out = []
            for result, text, kind in self.revision.class_bases.get(class_symbol, []):
                if kind == "class":
                    out.extend((target, result.status == "resolved") for target in result.targets)
                elif kind != "terminal":
                    out.append((Marker(kind, class_symbol, text), True))
            self.memo[key] = out
        return self.memo[key]

    def depth_marker(self, class_symbol):
        key = ("depth", class_symbol)
        if key not in self.memo:
            self.memo[key] = Marker("depth", class_symbol)
        return self.memo[key]

    @staticmethod
    def c3_merge(sequences):
        """C3's merge: take the first head no sequence holds in its tail, drop it from every sequence it heads, and
        repeat; None when every head is held."""
        sequences = [list(sequence) for sequence in sequences if sequence]
        out = []
        while sequences:
            head = next((s[0] for s in sequences if not any(s[0] in other[1:] for other in sequences)), None)
            if head is None:
                return None
            out.append(head)
            sequences = [s[1:] if s[0] == head else s for s in sequences]
            sequences = [s for s in sequences if s]
        return out

    def linearization(self, class_symbol, budget=ANCESTOR_DEPTH):
        """C3: the class, then the merge of its bases' linearizations and its bases in order. A class at the depth bound
        stands for its unread ancestry with one depth marker. None when no consistent order exists: the merge blocks, a
        base repeats, or a class reaches itself."""
        key = ("order", class_symbol, budget)
        if key not in self.memo:
            bases = [base for base, _ in self.bases_of(class_symbol)]
            if not bases:
                order = [class_symbol]
            elif budget == 0:
                order = [class_symbol, self.depth_marker(class_symbol)]
            else:
                heads = [[base] if isinstance(base, Marker) else self.linearization(base, budget - 1) for base in bases]
                merged = None if any(head is None or class_symbol in head for head in heads) else self.c3_merge(heads + [bases])
                order = None if merged is None else [class_symbol] + merged
            self.memo[key] = order
        return self.memo[key]

    def reached(self, subject, element):
        """Every element the known bases put after an element in any order Python may build for the subject: each class
        comes before its bases, each base before the bases listed after it, and a class at the depth bound before its
        depth marker. What an unknown base's own ancestry holds is not known, so it fixes nothing."""
        key = ("reached", subject, element)
        if key not in self.memo:
            successors = {}
            for current in self.linearization(subject):
                if isinstance(current, Marker):
                    if current.kind == "depth":
                        successors.setdefault(current.owner, []).append(current)
                    continue
                bases = [base for base, _ in self.bases_of(current)]
                successors.setdefault(current, []).extend(bases)
                for earlier, later in zip(bases, bases[1:]):
                    successors.setdefault(earlier, []).append(later)
            seen, stack = set(), [element]
            while stack:
                for later in successors.get(stack.pop(), ()):
                    if later not in seen:
                        seen.add(later)
                        stack.append(later)
            self.memo[key] = seen
        return self.memo[key]

    def certain(self, subject):
        """The classes the subject reaches through bases that resolve, never through a candidate base."""
        key = ("certain", subject)
        if key not in self.memo:
            seen, stack = {subject}, [subject]
            while stack:
                for base, sure in self.bases_of(stack.pop()):
                    if sure and not isinstance(base, Marker) and base not in seen:
                        seen.add(base)
                        stack.append(base)
            self.memo[key] = seen
        return self.memo[key]

    def first_definer(self, subject, member, after=None):
        """The member's first definer in the subject's linearization, after the class named by after when given. Every
        marker passed before it may supply the member first. An unknown or depth marker after it may too unless the
        known bases put the definer first, since the classes such a marker hides may include a subclass of the definer;
        an external marker keeps its place, since its ancestry holds no repository class."""
        key = ("definer", subject, member, after)
        if key in self.memo:
            return self.memo[key]
        order = self.linearization(subject)
        found = None
        if order is None:
            found = Definer(reason="inconsistent_mro")
        elif after is not None and after not in order:
            found = Definer(reason="ancestor_depth", depth=True)
        else:
            passed = []
            for position in range(order.index(after) + 1 if after is not None else 0, len(order)):
                element = order[position]
                if isinstance(element, Marker):
                    passed.append(element)
                    continue
                target = self.revision.members.get(element, {}).get(member)
                if target is None:
                    continue
                reached = self.reached(subject, element)
                doubtful = passed + [m for m in order[position + 1:] if isinstance(m, Marker) and m.kind != "external" and m not in reached]
                found = Definer(target, element, element in self.certain(subject), [m for m in doubtful if m.kind != "depth"], any(m.kind == "depth" for m in doubtful))
                break
            if found is None:
                kinds = {marker.kind for marker in passed}
                found = Definer(reason=next((reason for kind, reason in MARKER_REASONS if kind in kinds), "member_missing"), depth="depth" in kinds)
        self.memo[key] = found
        return found
