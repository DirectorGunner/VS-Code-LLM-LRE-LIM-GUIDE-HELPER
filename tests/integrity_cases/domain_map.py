"""CODEX I-01 contract: no invariant, reference, or gated operation may exist unmapped.

The point of these cases is drift, not the current mapping. Every named invariant the scanners can
emit, every ``REFERENCES`` pair the orphan sweep can report, and every operation that gates itself on
a domain block is discovered FROM SOURCE and matched against the declared registry. Adding a scanner
result, a reference pair, or a gate site without declaring its domain fails here rather than landing
silently in whichever bucket happened to be the default.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests._harness import REPO_ROOT

from kaizen_components.code_line_audit_schema import CODE_AUDIT_REFERENCES
from kaizen_components.database_lifecycle import integrity_report as report
from kaizen_components.db_schema import REFERENCES


# The declared invariant ids, pinned by literal in ONE place. ``InvariantDescriptor.id`` is the
# identity every consumer keys on -- ``integrity_report.partition`` stamps it into each failure entry,
# and the Bell, the extension's integrity reader and the consumer map all read those entries -- so a
# rename is a cross-surface break. Nothing else pinned them: the uniqueness and vocabulary cases below
# constrain the SHAPE of the ids and say nothing about their values, and a mutation that renamed 13 of
# these 14 left the whole suite green. Declared as a mapping rather than a bare set so that pointing an
# existing id at a different invariant -- which changes what a consumer's key means without changing
# any name -- fails here too.
PINNED_INVARIANT_IDS: dict[str, str] = {
    "record.parent_completed_with_live_children": "parent_completed_with_live_children",
    "mpw.model_io_integrity": "model_io_integrity",
    "mpw.provider_io_exact_append_only": "provider_io_exact_append_only",
    "q11.verification_code_singletons": "verification_code_singletons",
    "q11.verification_code_directory_graph": "verification_code_directory_graph",
    "q11.verification_code_file_line_metrics": "verification_code_file_line_metrics",
    "q11.code_vector_reranker_profiles": "code_vector_reranker_profiles",
    "vec.code_vector_shard": "code_vector_shard",
    "vec.code_vector_blank_absence": "code_vector_blank_absence",
    "vec.code_vector_native_shape": "code_vector_native_shape",
    "vec.code_vector_file_status": "code_vector_file_status",
    "vec.verification_code_profile_payloads": "verification_code_profile_payloads",
    "vec.verification_code_build_lease": "verification_code_build_lease",
    "vec.verification_code_capacity_arithmetic": "verification_code_capacity_arithmetic",
}


def _declared_invariant_names(path: Path) -> set[str]:
    """Invariant names a scanner module can emit: ``*_invariant("name", ...)`` plus ``{"invariant": "name"}``."""

    found: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            label = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
            first = node.args[0] if node.args else None
            if (label.endswith("_invariant") and isinstance(first, ast.Constant)
                    and isinstance(first.value, str)):
                found.add(first.value)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (isinstance(key, ast.Constant) and key.value == "invariant"
                        and isinstance(value, ast.Constant) and isinstance(value.value, str)):
                    found.add(value.value)
    return found


def _gate_operation_literals() -> list[tuple[str, str]]:
    """Every ``(source, literal)`` passed as the operation argument of a declared gate accessor."""

    package = Path(REPO_ROOT) / "kaizen_components"
    sites: list[tuple[str, str]] = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            label = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
            if label not in report.GATE_ACCESSOR_NAMES or len(node.args) < 2:
                continue
            operation = node.args[1]
            if isinstance(operation, ast.Constant) and isinstance(operation.value, str):
                sites.append((path.relative_to(package).as_posix(), operation.value))
    return sites


class IntegrityDomainMapPart:
    """Bound to a ``TestCase`` in ``tests/test_schema``."""

    def test_every_reference_pair_has_exactly_one_declared_domain(self) -> None:
        """The declared reference map and ``REFERENCES`` agree in BOTH directions."""

        declared = set(report.REFERENCE_DOMAINS)
        live = set(REFERENCES)
        self.assertEqual(sorted(declared - live), [], "declared reference pairs that no longer exist")
        self.assertEqual(sorted(live - declared), [], "REFERENCES pairs with no declared domain")
        self.assertEqual(len(report.REFERENCE_DOMAINS), len(REFERENCES))

    def test_code_audit_reference_pairs_are_the_q11_inventory_domain(self) -> None:
        """Membership of ``CODE_AUDIT_REFERENCES`` IS the Q11 domain claim; it is not restated by hand."""

        for pair in CODE_AUDIT_REFERENCES:
            self.assertEqual(report.REFERENCE_DOMAINS[tuple(pair)], "q11_inventory", pair)

    def test_every_scanner_invariant_name_is_declared(self) -> None:
        """Static scan of the scanner modules: no emitted invariant name is missing from the registry."""

        emitted: set[str] = set()
        for relative in report.SCANNER_MODULES:
            source = Path(REPO_ROOT) / relative
            self.assertTrue(source.is_file(), f"declared scanner module is missing: {relative}")
            emitted |= _declared_invariant_names(source)
        declared = {descriptor.invariant for descriptor in report.INVARIANT_DESCRIPTORS}
        self.assertEqual(sorted(emitted - declared), [], "scanner invariants with no declared domain")
        self.assertEqual(sorted(declared - emitted), [], "declared invariants no scanner emits")

    def test_every_declared_invariant_id_is_pinned_by_literal(self) -> None:
        """The ids consumers key on are a contract, not a convention: a rename fails HERE, by name.

        Reported as three set differences rather than one equality so the message says which id
        disappeared, which arrived unpinned, and which now names a different invariant. "The sets
        differ" would leave the reader to diff fourteen strings by eye.
        """

        declared = {descriptor.id: descriptor.invariant for descriptor in report.INVARIANT_DESCRIPTORS}
        self.assertEqual(
            sorted(set(PINNED_INVARIANT_IDS) - set(declared)), [],
            "pinned invariant ids source no longer declares -- renamed or removed, and every consumer "
            "keyed on them breaks silently",
        )
        self.assertEqual(
            sorted(set(declared) - set(PINNED_INVARIANT_IDS)), [],
            "invariant ids source declares that nothing pins; add them to PINNED_INVARIANT_IDS",
        )
        self.assertEqual(
            sorted(f"{identifier}: pinned to {invariant!r}, now names {declared[identifier]!r}"
                   for identifier, invariant in PINNED_INVARIANT_IDS.items()
                   if declared[identifier] != invariant),
            [],
            "invariant ids that were re-pointed at a different invariant",
        )

    def test_descriptor_fields_are_inside_the_declared_vocabularies(self) -> None:
        """Stable id, domain, severity, and scanner mode are all drawn from closed sets, and ids are unique."""

        ids = [descriptor.id for descriptor in report.INVARIANT_DESCRIPTORS]
        self.assertEqual(len(set(ids)), len(ids), "invariant ids are not unique")
        for descriptor in report.INVARIANT_DESCRIPTORS:
            self.assertIn(descriptor.domain, report.DOMAINS, descriptor.id)
            self.assertIn(descriptor.severity, report.SEVERITIES, descriptor.id)
            self.assertTrue(descriptor.modes, descriptor.id)
            for mode in descriptor.modes:
                self.assertIn(mode, report.SCAN_MODES, descriptor.id)
        for pair, domain in report.REFERENCE_DOMAINS.items():
            self.assertIn(domain, report.DOMAINS, pair)

    def test_derived_vector_invariants_are_not_required_at_startup(self) -> None:
        """The vector plane is operator-full only: startup may not depend on a scan it must not run."""

        for descriptor in report.INVARIANT_DESCRIPTORS:
            if descriptor.domain == "derived_vectors":
                self.assertEqual(descriptor.modes, ("operator-full",), descriptor.id)
            else:
                self.assertIn("startup-safe", descriptor.modes, descriptor.id)

    def test_every_gated_operation_names_a_declared_domain(self) -> None:
        """A gate may only depend on one of the four declared domains."""

        self.assertTrue(report.GATED_OPERATIONS)
        for operation, domain in report.GATED_OPERATIONS.items():
            self.assertIn(domain, report.DOMAINS, operation)

    def test_no_source_gate_site_uses_an_undeclared_operation(self) -> None:
        """Static scan of ``kaizen_components``: an unmapped gated operation fails HERE, not in production."""

        sites = _gate_operation_literals()
        self.assertTrue(sites, "no gate site found; the accessor names in GATE_ACCESSOR_NAMES have drifted")
        undeclared = sorted(
            f"{source}: {operation}" for source, operation in sites
            if operation not in report.GATED_OPERATIONS
        )
        self.assertEqual(undeclared, [], "gate sites naming an undeclared operation")

    def test_an_unmapped_gated_operation_is_refused_at_the_accessor(self) -> None:
        """The runtime accessor fails closed on an operation nobody declared."""

        empty = report.partition(relationships=[], invariants=[], mode="operator-full", derived=None)
        with self.assertRaises(KeyError):
            report.integrity_domain(empty, "supervisor.operation_nobody_declared")

    def test_an_unmapped_invariant_is_reported_rather_than_silently_bucketed(self) -> None:
        """An undeclared scanner result lands in ``unmapped`` and darkens no domain."""

        partitioned = report.partition(
            relationships=[],
            invariants=[{"invariant": "invented_invariant", "violations": 3, "sample": []}],
            mode="operator-full",
            derived=None,
        )
        self.assertEqual(partitioned["unmapped"], ["invariant:invented_invariant"])
        for domain in ("record_reads", "model_provider_writes", "q11_inventory"):
            self.assertIs(partitioned["domains"][domain]["ready"], True, domain)

    def test_every_domain_block_carries_the_fields_the_contract_requires(self) -> None:
        """ARC-066: per-domain readiness with a report version, an evaluation time, exact failing
        invariants per domain, and retryability."""

        partitioned = report.partition(
            relationships=[{"child": "model_io_entries.session_id", "parent": "agent_sessions.id",
                            "orphans": 2, "sample": [{"child_id": 1, "missing_ref": "gone"}]}],
            invariants=[],
            mode="operator-full",
        )
        self.assertEqual(partitioned["report_version"], report.REPORT_VERSION)
        self.assertTrue(partitioned["evaluated_at"])
        self.assertIn(partitioned["scan_mode"], report.SCAN_MODES)
        for domain in report.DOMAINS:
            block = partitioned["domains"][domain]
            for field in ("domain", "ready", "evaluated", "evaluated_at", "checks", "violations",
                          "retryable", "failures"):
                self.assertIn(field, block, domain)
        self.assertIn(partitioned["domains"]["derived_vectors"]["state"], report.DERIVED_VECTOR_STATES)
        failure = partitioned["domains"]["model_provider_writes"]["failures"][0]
        self.assertEqual(
            set(failure), {"id", "invariant", "violations", "severity", "retryable"}, failure,
        )
        self.assertEqual(failure["violations"], 2, failure)
