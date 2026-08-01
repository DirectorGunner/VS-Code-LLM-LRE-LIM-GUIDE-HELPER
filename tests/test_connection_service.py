from __future__ import annotations

from copy import deepcopy
import unittest

from kaizen_components.orchestration.connection_service import (
    WORKFLOW_ROUTE_AUTHORITIES,
    WORKFLOW_ROUTES,
    project_workflow_capabilities,
)
from kaizen_components.orchestration.workflow_service import workflow_capabilities


class ConnectionServiceTest(unittest.TestCase):
    @staticmethod
    def route_matrix() -> dict[str, object]:
        return {
            "routes": [
                {
                    "route": route,
                    "available": False,
                    "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                    "code": f"DENIED_{route.upper()}",
                }
                for route in WORKFLOW_ROUTES
            ]
        }

    def test_complete_unproven_matrix_remains_explicitly_dark(self) -> None:
        projected = project_workflow_capabilities(workflow_capabilities("0.3.207"))
        self.assertEqual(tuple(projected), WORKFLOW_ROUTES)
        self.assertTrue(all(item["available"] is False for item in projected.values()))
        self.assertEqual(projected["stop"]["authority"], "query.stopTask")
        self.assertEqual(projected["pause"]["code"], "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")

    def test_malformed_or_partial_matrix_fails_all_routes_closed(self) -> None:
        for value in (None, {}, {"routes": []}, {"routes": [{"route": "stop", "available": True, "authority": "x"}]}):
            projected = project_workflow_capabilities(value)
            self.assertEqual(tuple(projected), WORKFLOW_ROUTES)
            self.assertTrue(all(item["code"] == "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE" for item in projected.values()))

    def test_bright_route_serializes_the_real_wire_shape(self) -> None:
        value = self.route_matrix()
        launch = value["routes"][0]  # type: ignore[index]
        launch["available"] = True
        launch.pop("code")
        projected = project_workflow_capabilities(value)
        self.assertEqual(projected["launch"], {
            "available": True,
            "code": None,
            "reason": "",
            "authority": "sdk_workflow",
        })

    def test_malformed_route_tuples_fail_the_complete_matrix_closed(self) -> None:
        cases: dict[str, dict[str, object]] = {}
        for name in ("swapped_authority", "bright_with_code", "dark_without_code", "bright_pause", "unknown_route", "duplicate_route"):
            cases[name] = deepcopy(self.route_matrix())
        cases["swapped_authority"]["routes"][0]["authority"] = "query.stopTask"  # type: ignore[index]
        cases["bright_with_code"]["routes"][0].update({"available": True, "code": "DENIED_STALE"})  # type: ignore[index]
        cases["dark_without_code"]["routes"][0].pop("code")  # type: ignore[index]
        cases["bright_pause"]["routes"][3].update({"available": True})  # type: ignore[index]
        cases["bright_pause"]["routes"][3].pop("code")  # type: ignore[index]
        cases["unknown_route"]["routes"][0]["route"] = "unknown"  # type: ignore[index]
        cases["duplicate_route"]["routes"].append(deepcopy(cases["duplicate_route"]["routes"][0]))  # type: ignore[index]
        for name, value in cases.items():
            with self.subTest(name=name):
                projected = project_workflow_capabilities(value)
                self.assertTrue(all(item["code"] == "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE" for item in projected.values()))


if __name__ == "__main__":
    unittest.main()
