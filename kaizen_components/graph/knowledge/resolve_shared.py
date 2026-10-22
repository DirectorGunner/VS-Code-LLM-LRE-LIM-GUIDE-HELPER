"""The members the Resolver parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from typing import Any

from kaizen_components.graph.knowledge.resolve import Definer
from kaizen_components.graph.knowledge.resolve_bases import Resolution


class ResolverShared:
    memo: dict[Any, Any]
    revision: Any

    def first_definer(self, subject, member, after=...) -> Definer: ...
    def resolve_callee(self, scope, func) -> Resolution: ...
