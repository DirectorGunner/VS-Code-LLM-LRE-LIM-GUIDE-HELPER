"""Bind the fault-injection matrix to reality, in both directions (plan task 9.1).

The failure mode this exists to prevent: a coverage map that lists crash boundaries and asserts they
are covered, with no mechanical link to the tests that cover them. Such a map rots the first time a
test is renamed, and until then it reads as reassurance while proving nothing.

Forward, so the map cannot claim coverage that is not there: every selector a row declares must name
a class and a method that exist, and a lane must actually collect that class -- a test written in a
subpackage that no lane module binds does not run, and citing it would be a lie the file system
cannot detect. Reverse, so the map cannot fall silently behind the tree: every module that reaches
``tests/_crash_seams.py`` must be named by a row, so a crash-seam consumer added later without a row
fails here rather than quietly widening the uncovered surface.

Declared gaps are bound too, in the opposite sense: a row's ``gaps`` entry must exist and must be
reachable from no lane. That keeps an honest "written but never run" record honest in both
directions -- it fails if the test disappears, and it fails once someone mounts it, which is the
moment the row should stop calling it a gap.
"""

from __future__ import annotations

import ast
import unittest

from tests.fault_matrix_cases import matrix
from tests.fault_matrix_cases.matrix import MATRIX, SEAM_SUPPORT


class FaultMatrixForwardBindingTest(unittest.TestCase):
    """Every declared boundary resolves to a test that exists and that a lane runs."""

    def test_every_declared_selector_names_a_class_and_method_that_exist(self) -> None:
        missing = []
        for row in MATRIX:
            for selector in row.covers + row.gaps:
                module, class_name, method = matrix.parse_selector(selector)
                node = matrix.class_node(module, class_name)
                if node is None:
                    missing.append(f"{row.area}: {selector} -- no such class")
                elif method is not None and method not in matrix.method_names(node):
                    missing.append(f"{row.area}: {selector} -- class exists, method does not")
        self.assertEqual(missing, [], "matrix rows name tests that are not in the tree:\n" + "\n".join(missing))

    def test_every_declared_coverage_is_collected_by_a_lane(self) -> None:
        unmounted = []
        for row in MATRIX:
            for selector in row.covers:
                if not matrix.mounts(selector):
                    unmounted.append(f"{row.area}: {selector}")
        self.assertEqual(
            unmounted, [],
            "matrix rows claim coverage from tests no lane collects, so nothing runs them:\n"
            + "\n".join(unmounted),
        )

    def test_every_declared_gap_is_still_reached_by_no_lane(self) -> None:
        no_longer_gaps = []
        for row in MATRIX:
            for selector in row.gaps:
                found = matrix.mounts(selector)
                if found:
                    where = ", ".join(f"{mount.module} ({mount.lane}, {mount.shape})" for mount in found)
                    no_longer_gaps.append(f"{row.area}: {selector} now runs in {where}")
        self.assertEqual(
            no_longer_gaps, [],
            "a declared gap has been closed; promote it out of 'gaps' into 'covers':\n"
            + "\n".join(no_longer_gaps),
        )

    def test_every_named_artifact_outside_the_python_lanes_exists(self) -> None:
        absent = [
            f"{row.area}: {relative}"
            for row in MATRIX
            for relative in row.elsewhere
            if not (matrix.REPO_ROOT / relative).exists()
        ]
        self.assertEqual(absent, [], "rows point at files that are gone:\n" + "\n".join(absent))


class FaultMatrixReverseBindingTest(unittest.TestCase):
    """Every crash-seam consumer is accounted for, so the matrix cannot fall behind the tree."""

    def test_every_crash_seam_consumer_is_named_by_a_row(self) -> None:
        consumers = matrix.crash_seam_consumers()
        accounted = matrix.cited_modules() | set(SEAM_SUPPORT)
        orphans = sorted(set(consumers) - accounted)
        self.assertEqual(
            orphans, [],
            "these modules inject a crash seam but no fault-injection matrix row names them; add a "
            "row to tests/fault_matrix_cases/matrix.py, or list the module in SEAM_SUPPORT if it "
            "carries no test of its own:\n"
            + "\n".join(f"{name} ({consumers[name]})" for name in orphans),
        )

    def test_the_scan_sees_a_seam_reached_from_inside_a_subprocess_script(self) -> None:
        consumers = matrix.crash_seam_consumers()
        self.assertEqual(
            consumers.get("tests.test_schema"), "embedded",
            "the durability drill reaches the seam from a string constant; a scan that only sees "
            "real imports would miss it and the reverse direction would have a blind spot",
        )

    def test_this_package_declares_every_module_the_seam_sweep_skips(self) -> None:
        self.assertEqual(
            matrix.package_modules_on_disk(), tuple(sorted(matrix.PACKAGE_MODULES)),
            "the seam sweep skips this whole package, so its contents are declared rather than "
            "assumed; an undeclared module here could reach the seams without owing a matrix row, "
            "and a second matrix landed beside this one would otherwise go unnoticed",
        )

    def test_a_seam_support_module_still_consumes_a_seam_and_declares_no_test(self) -> None:
        consumers = matrix.crash_seam_consumers()
        problems = []
        for dotted in SEAM_SUPPORT:
            if dotted not in consumers:
                problems.append(f"{dotted}: listed as seam support but reaches no seam")
                continue
            parsed = matrix.tree(dotted)
            declared = sorted(
                name
                for node in (parsed.body if parsed else [])
                if isinstance(node, ast.ClassDef)
                for name in matrix.method_names(node)
            )
            if declared:
                problems.append(f"{dotted}: exempt but declares tests {declared}")
        self.assertEqual(
            problems, [],
            "SEAM_SUPPORT is only for consumers that carry no test of their own:\n" + "\n".join(problems),
        )


class FaultMatrixShapeTest(unittest.TestCase):
    """The table itself: every row bound to something, and the rulings' additions present."""

    def test_every_row_is_bound_to_something_that_exists(self) -> None:
        unbound = [row.area for row in MATRIX if not (row.covers or row.gaps or row.elsewhere)]
        self.assertEqual(unbound, [], f"rows asserting nothing: {unbound}")

    def test_no_boundary_is_declared_twice(self) -> None:
        areas = [row.area for row in MATRIX]
        self.assertEqual(sorted(areas), sorted(set(areas)), "duplicate boundary rows")

    def test_every_row_declares_a_known_origin(self) -> None:
        unknown = {row.area: row.origin for row in MATRIX if row.origin not in matrix.ORIGINS}
        self.assertEqual(unknown, {}, f"rows with an origin outside {matrix.ORIGINS}: {unknown}")

    def test_the_rows_the_rulings_added_are_present(self) -> None:
        added = {
            row.area: row.origin
            for row in MATRIX
            if row.origin in (matrix.D01, matrix.D02, matrix.D03)
        }
        self.assertEqual(
            added,
            {
                "Restore asymmetry": matrix.D01,
                "Drift window": matrix.D01,
                "Torn promotion": matrix.D02,
                "Payload bound": matrix.D02,
                "Schema difference": matrix.D03,
            },
            "memo P-06b adopts CLAUDE's table with the rows D-01, D-02 and D-03 add to it",
        )

    def test_the_rendered_view_carries_every_row(self) -> None:
        view = matrix.render()
        for row in MATRIX:
            self.assertIn(row.area, view, f"{row.area} is missing from the rendered matrix")
        self.assertIn(f"{len(MATRIX)} boundaries", view)


if __name__ == "__main__":
    unittest.main()
