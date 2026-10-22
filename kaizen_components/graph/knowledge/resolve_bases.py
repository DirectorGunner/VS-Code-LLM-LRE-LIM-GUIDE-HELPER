"""The resolution record and the class-base rules of the resolver.

Resolution carries one answer of the resolver (resolved, candidate, module or unresolved). ResolverBasesPart holds the
rules a class member resolves by across repository classes: the subclasses of a class, dispatch on an instance and
through super(), and the kind of a base expression; Resolver inherits it and supplies the linearization, the first
definer and the expression resolution it calls.
"""

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kaizen_components.graph.knowledge.resolve_shared import ResolverShared
else:
    ResolverShared = object

OVERRIDE_LIMIT = 24
EXTERNAL_REASONS = frozenset({"builtin", "stdlib", "third_party", "external_member"})


class Resolution:
    """status is resolved, candidate, module or unresolved; targets are symbol ids, or the module path for module; bases
    are the unresolved bases that may supply a member before its targets, each as its class and its spelling; truncated
    names each bound that cut the search, ancestor_depth or candidate_limit."""
    __slots__ = ("status", "targets", "reason", "rule", "candidates", "bases", "truncated")

    def __init__(self, status, targets=(), reason=None, rule=None, candidates=(), bases=(), truncated=()):
        self.status = status
        self.targets = list(targets)
        self.reason = reason
        self.rule = rule
        self.candidates = list(candidates)
        self.bases = [list(pair) for pair in bases]
        self.truncated = list(truncated)

    @staticmethod
    def resolved(target, rule):
        return Resolution("resolved", [target], rule=rule)

    @staticmethod
    def unresolved(reason, candidates=()):
        return Resolution("unresolved", reason=reason, candidates=candidates)

    @staticmethod
    def module(path):
        return Resolution("module", [path])


class ResolverBasesPart(ResolverShared):
    def subclasses_of(self, class_symbol):
        """Every repository subclass of a class, transitively, sorted."""
        key = ("subclasses", class_symbol)
        if key not in self.memo:
            seen, stack = set(), [class_symbol]
            while stack:
                for sub in self.revision.subclasses.get(stack.pop(), []):
                    if sub not in seen and sub != class_symbol:
                        seen.add(sub)
                        stack.append(sub)
            self.memo[key] = sorted(seen)
        return self.memo[key]

    def dispatch(self, class_symbol, member, after, overrides):
        """The member's definers for a lookup on a class, after the class named by after for super(): the first in the
        class's own linearization and, when dispatch may pick another, in each repository subclass's, passing over a
        subclass whose bases admit no order since it cannot exist. One definer resolves when only bases that resolve
        reach it and nothing may come before it; otherwise the definers form a candidate set within the candidate bound,
        named with the unresolved bases that may precede them and the bounds that cut the search."""
        own = self.first_definer(class_symbol, member, after)
        others = [found for found in (self.first_definer(sub, member, after) for sub in self.subclasses_of(class_symbol)) if found.reason != "inconsistent_mro"] if overrides else []
        defined = ([own] if own.target is not None else []) + [found for found in others if found.target is not None]
        extra = sorted({found.target for found in defined if found.target is not None} - {own.target})
        truncated = (["ancestor_depth"] if own.depth or any(found.depth for found in others) else []) + (["candidate_limit"] if len(extra) > OVERRIDE_LIMIT else [])
        extra = extra[:OVERRIDE_LIMIT]
        if own.target is None and (own.reason != "member_missing" or not extra):
            return Resolution.unresolved(own.reason, candidates=extra)
        bases = sorted({(marker.owner, marker.text) for found in defined for marker in found.markers})
        uncertain = any(not found.certain for found in defined)
        if own.target is None:
            rule, targets = "member of a subclass or a sibling base", extra
        else:
            rule = "super member" if after is not None else "class member" if own.owner == class_symbol else "inherited member"
            targets = [own.target] + extra
        rule += (" through a candidate base" if uncertain else "") + (", unresolved bases may precede it" if bases else "")
        rule += ", ancestry cut at the depth bound" if "ancestor_depth" in truncated else ""
        if own.target is not None and extra:
            rule += ", subclass orders as candidates" if after is not None else ", overrides as candidates"
        status = "resolved" if own.target is not None and not extra and not (uncertain or bases or truncated) else "candidate"
        return Resolution(status, targets, rule=rule, bases=bases, truncated=truncated)

    def instance_member(self, class_symbol, member, overrides):
        """self.member(), cls.member() or Class.member(): dispatch on an instance may pick a subclass's definer, an
        explicit class attribute never does."""
        return self.dispatch(class_symbol, member, None, overrides)

    def super_member(self, class_symbol, member):
        return self.dispatch(class_symbol, member, class_symbol, True)

    def resolve_base(self, scope, expr):
        """A base class expression: a name or a module attribute naming a repository class."""
        result = self.resolve_callee(scope, expr)
        if result.status == "unresolved":
            return result
        classes = [t for t in result.targets if self.revision.is_class(t)]
        if not classes:
            return Resolution.unresolved("base_unresolved")
        return Resolution(result.status if len(classes) == len(result.targets) else "candidate", classes, rule=result.rule)

    def base_kind(self, scope, expr, result):
        """How a class base enters the linearization: class when it resolves to repository classes, terminal for the
        builtin object every order ends in, external for a class outside the repository, a subscripted one such as
        Generic[T] judged by its subscripted value, and unknown for anything else."""
        if result.status != "unresolved":
            return "class"
        if isinstance(expr, ast.Name) and expr.id == "object" and result.reason == "builtin":
            return "terminal"
        if isinstance(expr, ast.Subscript):
            result = self.resolve_callee(scope, expr.value)
        return "external" if result.status == "unresolved" and result.reason in EXTERNAL_REASONS else "unknown"
