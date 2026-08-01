"""Task 1.13 contract: the epoch fence stays ENGAGED, and ``assumed_epoch`` stays REQUIRED.

Task 1.13 exists because the fence was enforcing but never engaged: all four grantor actions defaulted
``assumed_epoch`` to ``None``, so the check never ran on any real call. The fix made the parameter
required. Nothing observed that fix. Every behavioural test passes ``assumed_epoch`` explicitly --
including ``assumed_epoch=None``, which exercises the refusal -- so re-adding ``= None`` to any grantor
signature would leave the whole suite green and silently restore the original defect.

The property those tests cannot state is an ABSENCE, so it is pinned statically rather than
behaviourally: for every action that engages the fence, the ``assumed_epoch`` parameter must EXIST and
carry NO default value. An AST sweep is the instrument because a default is a syntactic fact about a
signature -- ``inspect`` would work too, but only for the signatures that happen to be imported, and a
default reintroduced on a fragment nobody imports is exactly the case that must not slip through.

The grantor set is DISCOVERED, not listed. An action engages the fence when its own body calls
:func:`_fence_check` passing the ``assumed_epoch`` NAME, so a fifth leadership-sensitive mutation added
later inherits the required-parameter proof without anyone remembering to register it. Discovery alone
can rot in two directions, and both are closed here: a hard-coded fence argument
(``_fence_check(store, 0, epoch)``) makes an action stop counting as engaging, and deleting the call
altogether does the same, so :data:`FENCED_GRANTOR_ACTIONS` is asserted as a FLOOR -- the four known
grantor mutations must still be discovered. Shrinking the discovered set therefore fails here instead
of quietly narrowing what the sweep protects.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from tests._harness import REPO_ROOT


FLEET_PACKAGE = Path(REPO_ROOT) / "kaizen_components" / "fleet"

FENCE_GUARD = "_fence_check"
FENCE_PARAMETER = "assumed_epoch"

# The floor, not the definition: discovery may find MORE, never fewer.
FENCED_GRANTOR_ACTIONS = ("grant_lease", "renew_lease", "revoke_lease", "transfer_coordinator")


def _own_nodes(function: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.AST]:
    """Nodes belonging to ``function`` itself, pruning anything nested inside an inner def or class.

    A call inside a nested helper belongs to that helper's signature, not the enclosing one, so an
    unpruned walk would credit an outer function with a fence its own parameters do not guard.
    """

    stack: list[ast.AST] = [
        node for node in function.body
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            stack.append(child)


def _engages_fence(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True when this function's OWN body calls the fence guard with the ``assumed_epoch`` name.

    Passing the name is the point. ``_fence_check(store, 0, epoch)`` type-checks, runs, and disables
    the fence, so a literal argument must not read as an engaged fence.
    """

    for node in _own_nodes(function):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        label = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
        if label != FENCE_GUARD:
            continue
        passed = {argument.id for argument in node.args if isinstance(argument, ast.Name)}
        passed |= {
            keyword.value.id for keyword in node.keywords if isinstance(keyword.value, ast.Name)
        }
        if FENCE_PARAMETER in passed:
            return True
    return False


def _fence_parameter(
    function: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[bool, ast.expr | None]:
    """``(present, default)`` for ``assumed_epoch``; ``default is None`` means NO default value.

    The distinction this returns is the whole point of the sweep: a missing default is the Python AST's
    ``None`` placeholder, while a written ``= None`` is an ``ast.Constant`` whose value is ``None``.
    """

    positional = [*function.args.posonlyargs, *function.args.args]
    written: list[ast.expr | None] = list(function.args.defaults)
    aligned: list[ast.expr | None] = [None] * (len(positional) - len(written)) + written
    for argument, default in zip(positional, aligned):
        if argument.arg == FENCE_PARAMETER:
            return True, default
    for argument, default in zip(function.args.kwonlyargs, function.args.kw_defaults):
        if argument.arg == FENCE_PARAMETER:
            return True, default
    return False, None


def _functions(tree: ast.AST) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function definition in a module, nested ones included."""

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node


def fence_engaging_actions(root: Path) -> list[tuple[str, str, ast.FunctionDef]]:
    """Every ``(module, name, node)`` under ``root`` whose own body engages the epoch fence."""

    found: list[tuple[str, str, ast.FunctionDef]] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in _functions(tree):
            if _engages_fence(function):
                found.append((path.relative_to(root).as_posix(), function.name, function))
    return found


def fence_guard_definitions(root: Path) -> list[str]:
    """The module of every definition of the fence guard itself under ``root``.

    Deliberately no line number: the assertion is about how MANY guards exist and where they live, and
    pinning a line would turn any unrelated edit above it into a false failure.
    """

    sites: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in _functions(tree):
            if function.name == FENCE_GUARD:
                sites.append(path.relative_to(root).as_posix())
    return sites


class GrantorEpochFencePart:
    """Bound to a ``TestCase`` in ``tests/test_fleet_coordination`` and in a core-lane module."""

    def test_every_fence_engaging_action_requires_the_epoch(self) -> None:
        """No grantor mutation may carry a default for ``assumed_epoch``, now or after a fifth is added.

        This is the assertion the behavioural suite cannot make. Re-adding ``= None`` to any of these
        signatures restores task 1.13's original defect -- a fence that is enforcing but never engaged
        -- and it fails HERE, on the signature, rather than passing everywhere.
        """

        actions = fence_engaging_actions(FLEET_PACKAGE)
        self.assertTrue(actions, f"no fence-engaging action found; {FENCE_GUARD} has drifted")
        defaulted: list[str] = []
        missing: list[str] = []
        for module, name, function in actions:
            present, default = _fence_parameter(function)
            if not present:
                missing.append(f"{module}:{function.lineno} {name}")
            elif default is not None:
                defaulted.append(
                    f"{module}:{function.lineno} {name} = {ast.unparse(default)}",
                )
        self.assertEqual(
            missing, [], f"fence-engaging actions with no {FENCE_PARAMETER} parameter",
        )
        self.assertEqual(
            defaulted, [],
            f"{FENCE_PARAMETER} carries a default; an unfenced grantor path is reachable again",
        )

    def test_the_known_grantor_actions_still_engage_the_fence(self) -> None:
        """The discovered set is a floor, so it cannot rot by losing the call it is discovered by.

        Discovery keeps a fifth mutation covered for free, but a set that shrinks to nothing would also
        pass the required-parameter sweep vacuously. Deleting the ``_fence_check`` call from a grantor
        action, or hard-coding its epoch argument, fails here.
        """

        discovered = {name for _module, name, _function in fence_engaging_actions(FLEET_PACKAGE)}
        self.assertEqual(
            sorted(set(FENCED_GRANTOR_ACTIONS) - discovered), [],
            "grantor actions that no longer engage the epoch fence with assumed_epoch",
        )

    def test_the_fence_guard_is_defined_exactly_once(self) -> None:
        """One guard, one refusal policy: a second copy could enforce something weaker unnoticed."""

        self.assertEqual(
            fence_guard_definitions(FLEET_PACKAGE),
            ["coordination_leases/coordinator_role.py"],
        )

    def test_the_sweep_tells_a_required_parameter_from_a_defaulted_one(self) -> None:
        """The instrument is only worth its green if it actually distinguishes the two spellings.

        Every form the fence parameter could be written in is probed: keyword-only and positional,
        defaulted with ``None`` and with a falsy integer, a hard-coded fence argument, and a call that
        belongs to a nested helper rather than to its enclosing function.
        """

        source = (
            "def required_kwonly(store, *, assumed_epoch: int | None) -> None:\n"
            "    _fence_check(store, assumed_epoch, 0)\n"
            "def defaulted_kwonly(store, *, assumed_epoch: int | None = None) -> None:\n"
            "    _fence_check(store, assumed_epoch, 0)\n"
            "def defaulted_zero(store, *, assumed_epoch: int = 0) -> None:\n"
            "    _fence_check(store, assumed_epoch, 0)\n"
            "def required_positional(store, assumed_epoch) -> None:\n"
            "    _fence_check(store, assumed_epoch, 0)\n"
            "def defaulted_positional(store, assumed_epoch=None) -> None:\n"
            "    _fence_check(store, assumed_epoch, 0)\n"
            "def keyword_argument(store, *, assumed_epoch: int | None) -> None:\n"
            "    _fence_check(store, reduced_epoch=0, assumed_epoch=assumed_epoch)\n"
            "def hard_coded(store) -> None:\n"
            "    _fence_check(store, 0, 0)\n"
            "def unfenced(store, *, assumed_epoch: int | None = None) -> None:\n"
            "    store.append(assumed_epoch)\n"
            "def outer(store):\n"
            "    def inner(assumed_epoch=None):\n"
            "        _fence_check(store, assumed_epoch, 0)\n"
            "    return inner\n"
        )
        tree = ast.parse(source)
        engaging = {
            function.name: _fence_parameter(function)
            for function in _functions(tree) if _engages_fence(function)
        }
        self.assertEqual(
            sorted(engaging),
            ["defaulted_kwonly", "defaulted_positional", "defaulted_zero", "inner",
             "keyword_argument", "required_kwonly", "required_positional"],
            "the sweep must credit only the function whose OWN body fences on the named parameter",
        )
        for name in ("required_kwonly", "required_positional", "keyword_argument"):
            self.assertEqual(engaging[name], (True, None), name)
        for name, literal in (
            ("defaulted_kwonly", "None"), ("defaulted_positional", "None"), ("defaulted_zero", "0"),
            ("inner", "None"),
        ):
            present, default = engaging[name]
            self.assertTrue(present, name)
            self.assertIsNotNone(default, f"{name}: a written default must not read as required")
            self.assertEqual(ast.unparse(default), literal, name)
