"""The resolver fixtures against the independent oracle: every case of fixtures/cases.json is extracted as an in-memory
revision and compared with its expectations, including the unresolved bases and truncation a call site names, and the
oracle, Python's own symtable and a traced execution of each case's
entry that records every call from the case's code into its functions by caller, call-site line, callee spelling and
callee, runs again in a child process and must agree with the shipped fixtures/oracle_results.json. A resolved call that
ran must reach exactly its targets from its own site and a candidate call its candidates only, so a swapped connection
fails even when both callees ran and a unique resolution fails when its site also reached another function; a callee
the static answer cannot name is declared by the case, and a call the entry never runs is declared unexecuted rather
than confirmed. TypeScript cases run through the compiler bridge when node and the harness's tracked compiler are
installed and skip with the gap named otherwise."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import paths  # noqa: E402
from kaizen_components.graph.knowledge import typescript  # noqa: E402
from kaizen_components.graph.knowledge.inputs import is_test  # noqa: E402
from kaizen_components.graph.knowledge.revision import Revision  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402

FIXTURES = fixture.SUPPORT / "fixtures"
ORACLE = fixture.SUPPORT / "oracle.py"
RUN_PREFIX = re.compile(r'[A-Za-z]:/(?:[^"/]+/)*?oracle_run/')


def normalized(text):
    """The oracle's results with the absolute run directory, which an import error message and a resolved write path
    carry, replaced by one placeholder, so results from different run roots compare. The JSON text's escaped
    backslashes become slashes first, so both separators read the same."""
    return json.loads(RUN_PREFIX.sub("<run>/", text.replace("\\\\", "/")))


def sources_of(case):
    """The case's sources as text: a source given as a list of lines is joined, so a long fixture stays readable."""
    return {path: "\n".join(text) if isinstance(text, list) else text for path, text in case["sources"].items()}


def build(case, bridge):
    sources = sources_of(case)
    paths_ = sorted(sources)
    blobs = {path: sources[path].encode("utf-8") for path in paths_}
    return Revision(paths_, blobs, typescript=bridge if case.get("typescript") else None).extract()


def call_at(revision, owner, line, callee=None):
    """The resolver's answer for the call at a line of an owner: (status, targets, rule, reason, candidates, site), the
    site being the first evidence site found, which carries the named unresolved bases and the truncation."""
    found = []
    for (source, target, kind), edge in revision.edges.items():
        if source == owner and kind == "calls":
            for site in edge["sites"].values():
                if site["l"] == line and (callee is None or site.get("f") == callee):
                    found.append((site["st"], target, site["k"], site))
    unresolved = [row for row in revision.unresolved.get(owner, []) if row[0] == "calls" and row[1] == line and (callee is None or row[2] == callee)]
    if found:
        return found[0][0], sorted({target for _, target, _, _ in found}), found[0][2], None, [], found[0][3]
    if unresolved:
        row = unresolved[0]
        return "unresolved", [], None, row[3], list(row[4]), None
    return None, [], None, None, [], None


def check_calls(case, revision):
    """Each expected call's status, targets and rule, or reason and candidates; a resolved or candidate call's site
    must name exactly the unresolved bases and the truncation the case expects, none when it expects none."""
    failures = []
    for expected in case.get("calls", []):
        status, targets, rule, reason, candidates, site = call_at(revision, expected["owner"], expected["line"], expected.get("callee"))
        label = f"call {expected['owner']}:{expected['line']}" + (f" {expected['callee']}" if expected.get("callee") else "")
        if status != expected["status"]:
            failures.append(f"{label}: status {status} expected {expected['status']} (targets={targets} reason={reason})")
        elif status in ("resolved", "candidate"):
            if targets != sorted(expected["targets"]):
                failures.append(f"{label}: targets {targets} expected {sorted(expected['targets'])}")
            if expected.get("rule") and rule != expected["rule"]:
                failures.append(f"{label}: rule {rule!r} expected {expected['rule']!r}")
            if (site.get("u") or []) != expected.get("bases", []):
                failures.append(f"{label}: unresolved bases {site.get('u')} expected {expected.get('bases', [])}")
            if (site.get("tr") or []) != expected.get("truncated", []):
                failures.append(f"{label}: truncated {site.get('tr')} expected {expected.get('truncated', [])}")
        else:
            if reason != expected["reason"]:
                failures.append(f"{label}: reason {reason} expected {expected['reason']}")
            if "candidates" in expected and candidates != sorted(expected["candidates"]):
                failures.append(f"{label}: candidates {candidates} expected {expected['candidates']}")
    return failures


def check_edges(case, revision):
    failures = []
    for row in case.get("edges", []):
        source, target, kind = row[:3]
        edge = revision.edges.get((source, target, kind))
        if edge is None:
            failures.append(f"edge missing {row[:3]}")
            continue
        if len(row) > 3 and not any(site["st"] == row[3] for site in edge["sites"].values()):
            failures.append(f"edge {row[:3]}: no site with status {row[3]}; sites={list(edge['sites'].values())}")
        if len(row) > 4 and edge["ev"] != row[4]:
            failures.append(f"edge {row[:3]}: evidence {edge['ev']} expected {row[4]}")
    for row in case.get("absent", []):
        if tuple(row) in revision.edges:
            failures.append(f"edge present but must be absent {row}")
    for source, target, kind, line, rule in case.get("site_rules", []):
        edge = revision.edges.get((source, target, kind))
        sites = [site for site in (edge or {"sites": {}})["sites"].values() if site["l"] == line]
        if not sites or sites[0]["k"] != rule:
            failures.append(f"site rule {source}->{target} {kind} line {line}: {sites} expected rule {rule}")
    for source, target, kind, count in case.get("site_count", []):
        edge = revision.edges.get((source, target, kind))
        if edge is None or len(edge["sites"]) != count:
            failures.append(f"site count {source}->{target} {kind}: {len(edge['sites']) if edge else None} expected {count}")
    for expected in case.get("unresolved", []):
        rows = [row for row in revision.unresolved.get(expected["owner"], []) if row[0] == expected["kind"] and row[1] == expected["line"]]
        if not rows or rows[0][3] != expected["reason"]:
            failures.append(f"unresolved {expected}: {rows}")
    for owner, kind, line in case.get("unresolved_absent", []):
        rows = [row for row in revision.unresolved.get(owner, []) if row[0] == kind and row[1] == line]
        if rows:
            failures.append(f"unresolved rows at {owner} {kind} line {line} must be absent: {rows}")
    for path, flag in case.get("test_associated", {}).items():
        if is_test(path) != flag:
            failures.append(f"test-associated {path}: {is_test(path)} expected {flag}")
    return failures


def check_pair(expected, revision, pairs):
    """A resolved or candidate call against the pairs the traced entry recorded, each a call from the case's code into
    one of its functions by caller, call-site line, callee spelling and callee. Only a function has a frame to trace, so
    the comparison takes the case's function targets and the callees the entry reached from the call's own caller, line
    and spelling that are function nodes of the revision: a resolved call must have run into exactly its targets, and a
    candidate call into one or more of its candidates and nothing else, never all of them. A swapped connection fails
    even when both callees ran elsewhere, and a unique resolution fails when its site also ran into another function. A
    callee the static answer cannot name stays out of the comparison and is declared by the case: one reached through
    the unresolved bases the site names under through_bases, one that is no function node of the revision, as a lambda
    is, under unmodelled; each declaration must match what ran. A call the entry never runs neither confirms nor
    contradicts its static resolution: the case declares it with executed false, and the declaration is checked in turn."""
    functions = sorted(target for target in expected.get("targets", []) if revision.nodes.get(target, {}).get("kind") == "function")
    if expected["status"] not in ("resolved", "candidate") or not functions:
        return []
    label = f"call {expected['owner']}:{expected['line']}" + (f" {expected['callee']}" if expected.get("callee") else "")
    reached = {callee for caller, line, spelling, callee in pairs
               if (caller, line) == (expected["owner"], expected["line"]) and expected.get("callee", spelling) == spelling}
    if expected.get("executed") is False:
        return [f"{label} is declared unexecuted, yet under the entry it ran into {sorted(reached)}"] if reached else []
    unmodelled = sorted(callee for callee in reached if revision.nodes.get(callee, {}).get("kind") != "function")
    ran, through = sorted(reached.difference(unmodelled)), sorted(expected.get("through_bases", []))
    failures = []
    if unmodelled != sorted(expected.get("unmodelled", [])):
        failures.append(f"{label} ran into {unmodelled} under the entry, which no function node models, yet declares {sorted(expected.get('unmodelled', []))} under unmodelled")
    if through and not expected.get("bases"):
        failures.append(f"{label} declares {through} under through_bases, yet its site names no unresolved base")
    if not set(through) <= set(ran):
        failures.append(f"{label} declares {through} under through_bases, yet under the entry it ran into {ran}")
    if not ran:
        return failures + [f"{label}: no call from this site reached a function of the case under the entry, so no pair confirms it; extend the entry or declare the call unexecuted"]
    beyond = set(ran).difference(functions, through)
    unmet = set(functions).difference(ran) if expected["status"] == "resolved" else set()
    if beyond or unmet:
        allowed = f"not the resolved {functions}" if expected["status"] == "resolved" else f"beyond the candidates {functions}"
        failures.append(f"{label} ran into {ran} under the entry, {allowed}: a wrong connection")
    return failures


def check_oracle(case, revision, oracle):
    failures = []
    trace = (oracle or {}).get("trace")
    if trace is not None:
        if case.get("import_error"):
            if not trace["error"]:
                failures.append("expected an import error under execution")
        else:
            if trace["error"]:
                failures.append(f"oracle execution failed: {trace['error']}")
            traced = set(trace["calls"])
            for name in case.get("traced", []):
                if name not in traced:
                    failures.append(f"oracle did not trace {name}; traced={sorted(traced)}")
            for name in case.get("not_traced", []):
                if name in traced:
                    failures.append(f"oracle traced {name}, which the case says never runs")
            for expected in case.get("calls", []):
                failures += check_pair(expected, revision, trace["pairs"])
    for check in (oracle or {}).get("symtable", []):
        if not check["agrees"]:
            failures.append(f"symtable says {check['oracle']} for {check['name']} in {check['scope']} of {check['module']}, the case expected {check['expect']}")
    return failures


class ResolverFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))["cases"]
        cls.shipped_text = (FIXTURES / "oracle_results.json").read_text(encoding="utf-8")
        cls.shipped = json.loads(cls.shipped_text)
        cls.compiler = typescript.compiler_status(paths.ENGINE_ROOT)

    def setUp(self):
        self.work = fixture.scratch(self, "knowledge-resolver-")

    def test_oracle_results_are_current(self):
        out = self.work / "oracle_results.json"
        completed = subprocess.run([sys.executable, str(ORACLE), str(FIXTURES / "cases.json"), str(self.work / "oracle_run"), str(out)],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(normalized(out.read_text(encoding="utf-8")), normalized(self.shipped_text))
        self.assertFalse((self.work / "oracle_run").exists() and any((self.work / "oracle_run").iterdir()), "the oracle left case files behind")

    def test_every_case_against_its_expectations_and_the_oracle(self):
        limit = sys.getrecursionlimit()
        bridge = None
        if self.compiler["available"]:
            bridge = typescript.TypeScriptBridge(self.work / "ts_fixture_root", self.work / "ts_exchange")
        names = [case["name"] for case in self.cases]
        self.assertTrue(names)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), set(self.shipped["cases"]))
        for case in self.cases:
            with self.subTest(case=case["name"]):
                if case.get("typescript") and bridge is None:
                    self.skipTest(f"TypeScript case skipped: {self.compiler['reason']}")
                revision = build(case, bridge)
                self.assertTrue(all(kind == "calls" for _, _, kind in revision.edges))
                self.assertTrue(all(row[0] == "calls" for rows in revision.unresolved.values() for row in rows))
                failures = check_calls(case, revision) + check_edges(case, revision) + check_oracle(case, revision, self.shipped["cases"].get(case["name"]))
                self.assertEqual(failures, [], "\n".join(failures))
        exchange = self.work / "ts_exchange"
        self.assertFalse(exchange.exists() and any(exchange.iterdir()), "the compiler bridge left exchange files behind")
        if bridge is not None:
            self.assertTrue(bridge.version)
            self.assertEqual(bridge.failures, [])
        self.assertEqual(sys.getrecursionlimit(), limit, "extraction changed the interpreter's recursion limit")

    def test_the_pair_check_fails_a_swapped_connection_whose_callees_both_ran(self):
        case = next(case for case in self.cases if case["name"] == "swapped_callees")
        oracle = self.shipped["cases"]["swapped_callees"]
        revision = build(case, None)
        self.assertEqual(check_calls(case, revision) + check_oracle(case, revision, oracle), [])
        self.assertTrue({"x.py::first", "x.py::second"} <= set(oracle["trace"]["calls"]), "both callees ran, so a check of what ran anywhere passes the swap")
        swapped = [dict(call) for call in case["calls"]]
        for one, other in ((0, 1), (2, 3)):
            swapped[one]["targets"], swapped[other]["targets"] = swapped[other]["targets"], swapped[one]["targets"]
        failures = check_oracle({**case, "calls": swapped}, revision, oracle)
        self.assertEqual(len(failures), 4, failures)
        self.assertTrue(all(failure.endswith("a wrong connection") for failure in failures), failures)
        undeclared = [dict(call) for call in case["calls"]]
        del undeclared[4]["executed"]
        self.assertEqual(check_oracle({**case, "calls": undeclared}, revision, oracle),
                         ["call x.py::never:7: no call from this site reached a function of the case under the entry, so no pair confirms it; extend the entry or declare the call unexecuted"])
        declared = [dict(call) for call in case["calls"]]
        declared[0]["executed"] = False
        self.assertEqual(check_oracle({**case, "calls": declared}, revision, oracle), ["call x.py::run:4 is declared unexecuted, yet under the entry it ran into ['x.py::first']"])

    def test_the_pair_check_holds_a_site_to_every_callee_it_reached(self):
        """Functions a and b and a caller whose one site reached both, as the oracle traces it: a resolution to a and a
        candidate set holding a alone each fail, a resolution to both fails when a alone ran, a candidate set holding
        both passes whichever ran, and a callee beyond the static answer passes only as the case declares it, through an
        unresolved base the site names or as no function node."""
        revision = build({"sources": {"x.py": 'def a():\n    return "a"\n\n\ndef b():\n    return "b"\n\n\ndef caller(f):\n    return f()\n'}}, None)
        site, label = {"owner": "x.py::caller", "line": 10, "callee": "f"}, "call x.py::caller:10 f"
        both = [["x.py::caller", 10, "f", "x.py::a"], ["x.py::caller", 10, "f", "x.py::b"]]
        lambda_too = [both[0], ["x.py::caller", 10, "f", "x.py::caller::<lambda>"]]
        resolved, candidate = {**site, "status": "resolved", "targets": ["x.py::a"]}, {**site, "status": "candidate", "targets": ["x.py::a"]}
        self.assertEqual(check_pair(resolved, revision, both), [f"{label} ran into ['x.py::a', 'x.py::b'] under the entry, not the resolved ['x.py::a']: a wrong connection"])
        self.assertEqual(check_pair(candidate, revision, both), [f"{label} ran into ['x.py::a', 'x.py::b'] under the entry, beyond the candidates ['x.py::a']: a wrong connection"])
        self.assertEqual(check_pair({**resolved, "targets": ["x.py::a", "x.py::b"]}, revision, both[:1]),
                         [f"{label} ran into ['x.py::a'] under the entry, not the resolved ['x.py::a', 'x.py::b']: a wrong connection"])
        self.assertEqual([check_pair(resolved, revision, both[:1]), check_pair({**candidate, "targets": ["x.py::a", "x.py::b"]}, revision, both[:1]),
                          check_pair({**candidate, "targets": ["x.py::a", "x.py::b"]}, revision, both)], [[], [], []])
        through = {**candidate, "through_bases": ["x.py::b"]}
        self.assertEqual(check_pair(through, revision, both), [f"{label} declares ['x.py::b'] under through_bases, yet its site names no unresolved base"])
        self.assertEqual(check_pair({**through, "bases": [["x.py::caller", "f"]]}, revision, both), [])
        self.assertEqual(check_pair({**through, "bases": [["x.py::caller", "f"]]}, revision, both[:1]),
                         [f"{label} declares ['x.py::b'] under through_bases, yet under the entry it ran into ['x.py::a']"])
        self.assertEqual(check_pair(resolved, revision, lambda_too),
                         [f"{label} ran into ['x.py::caller::<lambda>'] under the entry, which no function node models, yet declares [] under unmodelled"])
        self.assertEqual(check_pair({**resolved, "unmodelled": ["x.py::caller::<lambda>"]}, revision, lambda_too), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.revision", "kaizen_components.graph.knowledge.resolve",
                 "kaizen_components.graph.knowledge.resolve_bases", "kaizen_components.graph.knowledge.python_extract",
                 "kaizen_components.graph.knowledge.scripts_md", "kaizen_components.graph.knowledge.typescript"],
}


if __name__ == "__main__":
    unittest.main()
