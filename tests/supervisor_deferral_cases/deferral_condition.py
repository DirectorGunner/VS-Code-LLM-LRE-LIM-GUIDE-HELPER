"""The Supervisor-extraction deferral is conditional, so its condition is measured here rather than asserted.

CODEX Q-05 (``AI/generation/Codex_Fix_Everything_Plan.md:435``) states the condition verbatim: "Supervisor:
measure ARC-043 compliance and actual change coupling after all boundaries stabilize; extract one held
collaborator only when a measured violation or repeated coupling justifies it." CLAUDE F-27
(``AI/generation/Claude_Fix_Everything_Plan.md:105``) names the five candidate collaborators and its own guard:
"One held collaborator at a time behind the unchanged facade (candidates: integrity gating, capability catalog,
vector status, session read model, fleet control ...); never combined with a feature or schema change."

Plan task 9.5 defers the extraction. A deferral whose condition nobody re-measures is not conditional, so both
legs of Q-05's condition are measured here from source, on every core-lane run:

* the **violation** leg -- no module of the Supervisor surface may breach the ARC-043 MUST ceiling. When one
  does, this fails, and the failure is the trigger: Q-05's condition is met and the deferral is over.
* the **coupling** leg -- each of F-27's five named candidates must already sit behind its own importable
  module, and every mixin part of the facade must resolve to a distinct module. Re-collapsing a collaborator
  into ``supervisor_core.py`` is the coupling regression the deferral assumes will not happen.

Two scoping choices are deliberate. The ceiling assertion covers the **Supervisor surface only**, not the
repository: at the time of writing ``tests/test_db_backup.py`` breaches the ceiling as a debt the task 2.4
ledger recorded and deliberately scheduled after concurrent execution, and a repository-wide assertion here
would convert that scheduled debt into a red core lane for every unrelated change. The SHOULD target is
reported but not asserted, because ARC-043 makes SHOULD a divergence that needs a recorded reason rather than
a release invariant, and two surface modules currently diverge with their reason recorded in the task 9.5
ledger.

The surface is discovered from source, never listed, so a supervision module added later is measured without
anyone remembering to add it here.
"""

from __future__ import annotations

import ast
import importlib
import tempfile
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT
from tests._fixture_isolation import inherited_test_root

from kaizen_components.code_line_audit import measure_code_file, parse_limits

ARCHITECTURE = REPO_ROOT / "docs" / "ARCHITECTURE_main.html"
ORCHESTRATION = REPO_ROOT / "kaizen_components" / "orchestration"
SUPERVISOR_FACADE = ORCHESTRATION / "supervisor.py"
SUPERVISOR_CORE = ORCHESTRATION / "supervisor_core.py"
SUPERVISION = ORCHESTRATION / "supervision"
WORK_ROOT = inherited_test_root()

# CLAUDE F-27's five named extraction candidates, each mapped to the modules that already hold it.
# The mapping is the finding: F-27 describes work still to do, and every candidate it names is already
# behind a module boundary. A candidate that stops resolving here means a collaborator moved back onto the
# facade, which is exactly the "repeated coupling" leg of Q-05's condition.
EXTRACTION_CANDIDATES: dict[str, tuple[str, ...]] = {
    "integrity gating": (
        "kaizen_components.orchestration.supervision.readiness",
        "kaizen_components.database_lifecycle.integrity_report",
    ),
    "capability catalog": (
        "kaizen_components.orchestration.supervision.capability_storage",
        "kaizen_components.orchestration.supervision.capability_refresh",
        "kaizen_components.orchestration.supervision.session_capabilities",
        "kaizen_components.orchestration.supervision.local_capabilities",
    ),
    "vector status": (
        "kaizen_components.code_vectors.status",
    ),
    "session read model": (
        "kaizen_components.orchestration.supervision.session_events",
        "kaizen_components.orchestration.supervision.session_commands",
        "kaizen_components.orchestration.supervision.session_requests",
    ),
    "fleet control": (
        "kaizen_components.orchestration.supervision.fleet_control",
    ),
}


def supervisor_surface() -> tuple[Path, ...]:
    """Every file the Supervisor facade is composed from, discovered from source rather than listed."""

    return (SUPERVISOR_FACADE, SUPERVISOR_CORE, *sorted(SUPERVISION.glob("*.py")))


def breaching_modules(paths: tuple[Path, ...], maximum: int) -> tuple[tuple[str, int], ...]:
    """Modules over the ARC-043 MUST ceiling, as ``(relative path, code lines)`` worst first.

    Shared by the live guard and by the sensitivity case, so the guard is proven to detect the condition
    it exists to detect rather than merely passing on a compliant tree.
    """

    measured = [(path, measure_code_file(path).code) for path in paths]
    over = [(path, code) for path, code in measured if code > maximum]
    over.sort(key=lambda row: (-row[1], row[0].as_posix()))
    return tuple((path.name, code) for path, code in over)


def _declared_parts() -> dict[str, str]:
    """Map ``Supervisor*Part`` to the supervision module it is imported from, read from the package init."""

    tree = ast.parse((SUPERVISION / "__init__.py").read_text(encoding="utf-8"))
    return {
        alias.name: node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
    }


def _facade_bases() -> tuple[str, ...]:
    """The base classes of ``class Supervisor`` in the facade module, in declaration order."""

    tree = ast.parse(SUPERVISOR_FACADE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Supervisor":
            return tuple(base.id for base in node.bases if isinstance(base, ast.Name))
    raise AssertionError("no class Supervisor found in kaizen_components/orchestration/supervisor.py")


class SupervisorSurfaceArc043Part:
    """Bound to a ``TestCase`` in ``tests/test_code_line_audit``."""

    def test_no_supervisor_surface_module_breaches_the_arc043_ceiling(self) -> None:
        """Q-05's "measured violation" leg. A breach here ends the deferral; it does not excuse it."""

        limits = parse_limits(ARCHITECTURE)
        surface = supervisor_surface()
        self.assertGreater(len(surface), 1, "supervisor surface discovery found no supervision modules")
        breaches = breaching_modules(surface, limits.maximum_lines)
        self.assertEqual(
            breaches, (),
            "ARC-043 MUST ceiling breached inside the Supervisor surface: "
            + ", ".join(f"{name} at {code} code lines" for name, code in breaches)
            + f" (ceiling {limits.maximum_lines}). CODEX Q-05 defers the Supervisor extraction only until a "
            "measured violation justifies it, so this is the trigger: extract one held collaborator behind "
            "the unchanged facade, never combined with a feature or schema change (CLAUDE F-27).",
        )

    def test_the_ceiling_guard_detects_an_injected_breach(self) -> None:
        """The guard's sensitivity, proven against a synthetic module rather than assumed."""

        limits = parse_limits(ARCHITECTURE)
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as raw:
            oversized = Path(raw) / "oversized.py"
            oversized.write_text("value = 1\n" * (limits.maximum_lines + 1), encoding="utf-8")
            compliant = Path(raw) / "compliant.py"
            compliant.write_text("value = 1\n" * limits.maximum_lines, encoding="utf-8")

            self.assertEqual(
                breaching_modules((oversized,), limits.maximum_lines),
                (("oversized.py", limits.maximum_lines + 1),),
            )
            self.assertEqual(breaching_modules((compliant,), limits.maximum_lines), ())


class SupervisorHeldCollaboratorPart:
    """Bound to a ``TestCase`` in ``tests/test_code_line_audit``."""

    def test_every_named_extraction_candidate_is_already_its_own_module(self) -> None:
        """Q-05's "repeated coupling" leg, against the five collaborators CLAUDE F-27 names by hand."""

        for candidate, modules in EXTRACTION_CANDIDATES.items():
            with self.subTest(candidate=candidate):
                self.assertTrue(modules, f"F-27 candidate {candidate!r} names no module")
                for dotted in modules:
                    imported = importlib.import_module(dotted)
                    origin = Path(imported.__file__ or "")
                    self.assertNotEqual(
                        origin, SUPERVISOR_CORE,
                        f"F-27 candidate {candidate!r} is held inside supervisor_core.py rather than behind "
                        "its own module; the coupling leg of CODEX Q-05's condition is met.",
                    )

    def test_every_facade_part_resolves_to_a_distinct_supervision_module(self) -> None:
        """No mixin part may be re-collapsed into the facade or share a module with another part."""

        declared = _declared_parts()
        bases = _facade_bases()
        self.assertTrue(bases, "class Supervisor declares no mixin bases")
        missing = tuple(base for base in bases if base not in declared)
        self.assertEqual(
            missing, (),
            f"Supervisor bases not imported from the supervision package: {missing}. A part declared outside "
            "supervision/ is a collaborator held on the facade again.",
        )
        modules = [declared[base] for base in bases]
        self.assertEqual(
            len(set(modules)), len(modules),
            "two Supervisor mixin parts share one supervision module; the facade's parts are no longer one "
            "module each, which is the coupling regression the task 9.5 deferral assumes will not happen.",
        )

    def test_supervisor_core_declares_no_mixin_part(self) -> None:
        """``supervisor_core.py`` carries the facade's shared state, never a part; parts live in modules."""

        tree = ast.parse(SUPERVISOR_CORE.read_text(encoding="utf-8"))
        inline = tuple(
            node.name for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            and node.name.startswith("Supervisor") and node.name.endswith("Part")
        )
        self.assertEqual(
            inline, (),
            f"mixin parts declared inside supervisor_core.py: {inline}. Every part belongs in its own "
            "supervision module (ARC-059); one declared here is a collaborator pulled back onto the facade.",
        )


if __name__ == "__main__":
    unittest.main()
