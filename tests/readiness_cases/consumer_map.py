"""CLAUDE F-09 contract: every readiness consumer names its domain, and the flat flag is gone.

The point of these cases is drift, not the current map. Every site that gates itself on readiness is
discovered FROM SOURCE with the domain literal it passes, and matched against the declared registry
in ``supervision/readiness.py``. A new gate that nobody declared fails here rather than reaching
production reading a domain it does not depend on.

The zero-reference proof is an AST sweep rather than a grep, and deliberately so. CLAUDE F-09's own
stated method -- "grep proves zero references outside tests" -- is red on a correct tree: task 3.1
named the retired flag in ``integrity_report.py``'s module docstring, so prose alone would fail a
grep. An AST sweep alone is also insufficient, because the attribute was read once through
``getattr(self, "_model_io_ready", False)`` and set five times inside embedded subprocess-script
string literals in tests. The sweep therefore covers attribute and name nodes AND every string
constant that is not a prose statement, which reaches the ``getattr`` form and the embedded scripts
while leaving docstrings alone.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from unittest import mock

from tests._harness import REPO_ROOT

from kaizen_components.database_lifecycle import integrity_report as report
from kaizen_components.orchestration.supervision import readiness


def _prose_string_nodes(tree: ast.AST) -> set[int]:
    """Ids of string constants used as a bare statement: module/class/function docstrings and asides.

    A string that IS a statement is prose. Every other string is a live value -- an argument, an
    element, an embedded script -- and is in scope for the zero-reference sweep.
    """

    return {
        id(node.value) for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }


def _enclosing_symbols(tree: ast.AST) -> dict[int, str]:
    """Line number -> name of the innermost function or class that spans it."""

    owner: dict[int, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        function = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        for line in range(node.lineno, (node.end_lineno or node.lineno) + 1):
            if function or line not in owner:
                owner[line] = node.name
    return owner


def _source_consumer_sites() -> list[tuple[str, str, str]]:
    """Every ``(module, symbol, domain)`` a readiness accessor is called with, read from source."""

    package = Path(REPO_ROOT) / readiness.CONSUMER_PACKAGE
    sites: list[tuple[str, str, str]] = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        symbols = _enclosing_symbols(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            label = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
            if label not in readiness.READINESS_ACCESSOR_NAMES or len(node.args) < 2:
                continue
            domain = node.args[1]
            if isinstance(domain, ast.Constant) and isinstance(domain.value, str):
                sites.append((
                    path.relative_to(package).as_posix(),
                    symbols.get(node.lineno, "<module>"),
                    domain.value,
                ))
    return sites


def _live_references(root: Path, name: str) -> list[str]:
    """``file:line`` of every live reference to ``name``: attribute, bare name, or non-prose string.

    Two files are exempt and only two: ``readiness.py``, where ``RETIRED_ATTRIBUTES`` DECLARES the
    retirement, and this module, which pins that tuple's contents so the declaration cannot be
    emptied to make the sweep pass. Everything else in both trees is in scope.
    """

    exempt = {
        (Path(REPO_ROOT) / readiness.CONSUMER_PACKAGE / "readiness.py").resolve(),
        Path(__file__).resolve(),
    }
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path.resolve() in exempt:
            continue
        text = path.read_text(encoding="utf-8")
        if name not in text:
            continue
        tree = ast.parse(text)
        prose = _prose_string_nodes(tree)
        relative = path.relative_to(REPO_ROOT).as_posix()
        seen: set[int] = set()
        for node in ast.walk(tree):
            hit = (
                (isinstance(node, ast.Attribute) and node.attr == name)
                or (isinstance(node, ast.Name) and node.id == name)
                or (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and name in node.value and id(node) not in prose)
            )
            if hit and node.lineno not in seen:
                seen.add(node.lineno)
                found.append(f"{relative}:{node.lineno}")
    return found


def _boot_gate(supervisor: object, scan: object) -> None:
    """Run the real ``_initialize_model_io`` against a stubbed control plane."""

    from kaizen_components.orchestration.supervision import boot_control

    with mock.patch("kaizen_components.db.ensure_schema"), \
            mock.patch("kaizen_components.db.integrity_scan", return_value=scan), \
            mock.patch("kaizen_components.db.fetch_all", return_value=[]), \
            mock.patch.object(boot_control, "recover_stranded_model_io", return_value=[]):
        supervisor._initialize_model_io()


def _scan(*, ready: bool) -> dict:
    """One partitioned report whose model/provider block is open or violated."""

    return report.partition(
        relationships=[],
        invariants=[] if ready else [{"invariant": "model_io_integrity", "violations": 2, "sample": []}],
        mode="startup-safe",
        derived=None,
    )


class ModelIOConsumerMapPart:
    """Bound to a ``TestCase`` in ``tests/test_model_io``."""

    def test_every_source_readiness_site_is_declared(self) -> None:
        """The declared consumer map and the source sites agree in BOTH directions, per occurrence."""

        found = Counter(_source_consumer_sites())
        self.assertTrue(found, "no readiness site found; READINESS_ACCESSOR_NAMES has drifted")
        declared = Counter(
            (site.module, site.symbol, site.domain) for site in readiness.DOMAIN_CONSUMERS
        )
        self.assertEqual(
            sorted((found - declared).elements()), [], "readiness sites with no declared domain",
        )
        self.assertEqual(
            sorted((declared - found).elements()), [], "declared consumers that no longer exist",
        )

    def test_the_declared_consumer_count_is_exact(self) -> None:
        """Thirteen gates plus one boot status expression: a site moved within a module still fails."""

        kinds = Counter(site.kind for site in readiness.DOMAIN_CONSUMERS)
        self.assertEqual(kinds, Counter({"gate": 13, "status": 1}), kinds)
        self.assertEqual(len(_source_consumer_sites()), 14)
        for site in readiness.DOMAIN_CONSUMERS:
            self.assertIn(site.kind, readiness.CONSUMER_KINDS, site)
            self.assertTrue(
                (Path(REPO_ROOT) / readiness.CONSUMER_PACKAGE / site.module).is_file(), site,
            )

    def test_every_declared_domain_is_a_real_domain_some_gate_establishes(self) -> None:
        """A consumer may only depend on a declared domain that a declared gate actually evaluates."""

        established = set(report.GATED_OPERATIONS.values())
        for site in readiness.DOMAIN_CONSUMERS:
            self.assertIn(site.domain, report.DOMAINS, site)
            self.assertIn(site.domain, established, site)

    def test_every_consumed_domain_is_evaluable_at_startup(self) -> None:
        """A consumed domain may not depend on a check boot must not run.

        The gate that opens these consumers runs in ``startup-safe`` mode, which never reaches the
        corpus shard (ARC-063). An invariant added to a consumed domain that only ``operator-full``
        can evaluate would make every consumer depend on evidence boot cannot collect, and it fails
        here rather than as a permanent dark capability in production.
        """

        consumed = {site.domain for site in readiness.DOMAIN_CONSUMERS}
        self.assertTrue(consumed)
        for descriptor in report.INVARIANT_DESCRIPTORS:
            if descriptor.domain in consumed:
                self.assertIn("startup-safe", descriptor.modes, descriptor.id)

    def test_the_retired_flag_has_zero_live_references(self) -> None:
        """No attribute, bare name, ``getattr`` string, or embedded script still names the flag."""

        self.assertEqual(readiness.RETIRED_ATTRIBUTES, ("_model_io_ready",))
        for name in readiness.RETIRED_ATTRIBUTES:
            for tree_root in ("kaizen_components", "tests"):
                self.assertEqual(
                    _live_references(Path(REPO_ROOT) / tree_root, name), [],
                    f"live references to the retired {name}",
                )

    def test_the_sweep_sees_the_string_forms_a_grep_or_a_naive_ast_walk_would_miss(self) -> None:
        """The zero-reference proof is only worth its green if it catches the forms that hid before."""

        source = (
            '"""Prose naming _probe_flag is not a reference."""\n'
            "value = getattr(self, '_probe_flag', False)\n"
            "script = 'sup._probe_flag = True\\n'\n"
            "plain = self._probe_flag\n"
        )
        tree = ast.parse(source)
        prose = _prose_string_nodes(tree)
        lines = sorted({
            node.lineno for node in ast.walk(tree)
            if (isinstance(node, ast.Attribute) and node.attr == "_probe_flag")
            or (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and "_probe_flag" in node.value and id(node) not in prose)
        })
        self.assertEqual(lines, [2, 3, 4], "the sweep must see the getattr string, the embedded "
                                          "script, and the attribute, and must not see the docstring")

    def test_the_readiness_accessor_fails_closed(self) -> None:
        """Absence is never read as readiness, on any of the ways state can be missing or false."""

        class _Bare:
            pass

        self.assertIs(readiness.domain_ready(_Bare(), "model_provider_writes"), False)
        for blocks in (
            None,
            {},
            "not a mapping",
            {"model_provider_writes": None},
            {"model_provider_writes": {}},
            {"model_provider_writes": {"evaluated": False, "ready": True}},
            {"model_provider_writes": {"evaluated": True, "ready": None}},
            {"model_provider_writes": {"evaluated": True, "ready": False}},
            {"model_provider_writes": {"evaluated": True, "ready": 1}},
            {"record_reads": {"evaluated": True, "ready": True}},
        ):
            probe = _Bare()
            probe._gate_domains = blocks
            self.assertIs(
                readiness.domain_ready(probe, "model_provider_writes"), False, blocks,
            )
        open_gate = _Bare()
        open_gate._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        self.assertIs(readiness.domain_ready(open_gate, "model_provider_writes"), True)
        self.assertIs(readiness.domain_ready(open_gate, "record_reads"), False)

    def test_boot_publishes_the_gate_domain_it_opened_on(self) -> None:
        """Both boot branches leave the consumed block and the published status telling one story."""

        from kaizen_components.orchestration.supervisor import Supervisor

        for ready in (True, False):
            with self.subTest(ready=ready):
                supervisor = Supervisor.__new__(Supervisor)
                supervisor.log = lambda _message: None
                supervisor.nonce = "consumer-map-fixture"
                supervisor._model_io_store = object()
                supervisor._gate_domains = None
                supervisor._model_io_status = None
                _boot_gate(supervisor, _scan(ready=ready))
                self.assertIs(supervisor._model_io_status["ready"], ready)
                self.assertIs(
                    readiness.domain_ready(supervisor, "model_provider_writes"), ready,
                    supervisor._gate_domains,
                )
                for domain in report.DOMAINS:
                    if domain != "model_provider_writes":
                        self.assertIs(readiness.domain_ready(supervisor, domain), False, domain)

    def test_a_gate_that_never_measured_its_domain_stays_closed(self) -> None:
        """A scan that raised before any block existed opens nothing; absence is not readiness."""

        from kaizen_components.orchestration.supervision import boot_control
        from kaizen_components.orchestration.supervisor import Supervisor

        supervisor = Supervisor.__new__(Supervisor)
        supervisor.log = lambda _message: None
        supervisor.nonce = "consumer-map-fixture"
        supervisor._model_io_store = object()
        supervisor._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        supervisor._model_io_status = None
        with mock.patch("kaizen_components.db.ensure_schema", side_effect=RuntimeError("no schema")), \
                mock.patch.object(boot_control, "recover_stranded_model_io", return_value=[]):
            supervisor._initialize_model_io()
        self.assertIs(supervisor._model_io_status["ready"], False)
        self.assertIs(readiness.domain_ready(supervisor, "model_provider_writes"), False)

    def test_the_published_denial_codes_are_unmoved(self) -> None:
        """Retiring the flag changed which branch is taken, never the code the denied branch names."""

        client = (Path(REPO_ROOT) / "extension" / "src" / "sessionReadClient.ts").read_text(
            encoding="utf-8",
        )
        for code in (
            "DENIED_PROVIDER_IO_PERSISTENCE",
            "DENIED_MODEL_IO_PERSISTENCE",
            "DENIED_MODEL_IO_INTEGRITY",
        ):
            self.assertIn(code, client, code)
        supervision = Path(REPO_ROOT) / readiness.CONSUMER_PACKAGE
        produced = "\n".join(
            path.read_text(encoding="utf-8") for path in sorted(supervision.rglob("*.py"))
        )
        for code in ("DENIED_MODEL_IO_PERSISTENCE", "DENIED_MODEL_IO_INTEGRITY",
                     "DENIED_AUDIT_OUTPUT_UNAVAILABLE"):
            self.assertIn(code, produced, code)
