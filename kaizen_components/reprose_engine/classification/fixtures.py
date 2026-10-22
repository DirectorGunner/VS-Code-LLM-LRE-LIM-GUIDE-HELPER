"""Run template examples against their rule contribution and report exact mismatches."""
from __future__ import annotations

from kaizen_components.paths import shown_error
from .catalog import using_catalog
from .ownership import matching_rules


def validate_fixtures(catalog):
    failures, checked = [], 0
    with using_catalog(catalog):
        for rule in catalog.rules:
            fixtures = rule["fixtures"]
            if not any(fixture.get("protected") for fixture in fixtures) and rule["effect"]["action"] == "preserve":
                failures.append({"rule": rule["id"], "field": "fixtures", "problem": "positive fixture missing"})
            if not any(not fixture.get("protected") for fixture in fixtures):
                failures.append({"rule": rule["id"], "field": "fixtures", "problem": "negative fixture missing"})
            for fixture in fixtures:
                checked += 1
                text = fixture.get("input")
                if text is None:
                    text = catalog.files[fixture["input_file"]]
                context = dict(fixture.get("context", {}))
                container = fixture.get("container", rule.get("scope", {}).get("containers", ("inline",))[0])
                try:
                    matches = [match for match in matching_rules(text, container=container, **context)
                               if match.rule_id == rule["id"]]
                    actual = [text[match.start:match.end] for match in matches]
                    expected = list(fixture.get("protected", ()))
                    if actual != expected:
                        failures.append({"rule": rule["id"], "fixture": fixture["name"],
                                         "expected": expected, "actual": actual})
                    for prose in fixture.get("rewrite", ()):
                        start = text.find(prose)
                        if start < 0 or any(match.start < start + len(prose) and match.end > start for match in matches):
                            failures.append({"rule": rule["id"], "fixture": fixture["name"], "excluded_prose": prose})
                except (ValueError, KeyError) as exc:
                    failures.append({"rule": rule["id"], "fixture": fixture["name"], "problem": shown_error(exc)})
        from .authoring_definitions import validate_authoring_fixtures

        authoring_checked, authoring_failures = validate_authoring_fixtures(catalog)
        checked += authoring_checked
        failures.extend(authoring_failures)
    return {"catalog_sha256": catalog.digest, "profile": catalog.profile,
            "authoring_policies": len(catalog.authoring),
            "rules": len(catalog.rules), "fixtures": checked, "failures": failures, "complete": True}
