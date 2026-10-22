"""Validate data-only authoring policies and literal request substitutions."""

from kaizen_components.paths import shown_error
from kaizen_components.message_display import capture as owned_capture, exception as display_exception
from string import Template

from ..authoring import author_contract
from .bounded_regex import ClassificationError, Pattern
from .matchers import validate_match

FIELDS = frozenset({"document_json", "author_contract_json", "units_json", "response_contract_json"})


def validate_definitions(catalog):
    for presentation in catalog.presentations.values():
        for field in ("instructions_file", "request_file", "repair_file"):
            name = presentation[field]
            if name not in catalog.files or not name.endswith(".md"):
                raise display_exception(
                    ClassificationError,
                    'template.validation.authoring.markdown',
                    presentation_id=owned_capture(presentation['id']),
                    name=owned_capture(name),
                )
            text = catalog.files[name]
            if not text.strip() or len(text) > 262144:
                raise display_exception(
                    ClassificationError,
                    'template.validation.authoring.presentation_size',
                    name=owned_capture(name),
                )
            template = Template(text)
            if field == "instructions_file":
                # The instructions may state the author contract's thresholds, nothing else, as placeholders.
                allowed = set(author_contract().get("thresholds") or ())
                if not template.is_valid() or not set(template.get_identifiers()) <= allowed:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.authoring.instructions_placeholders',
                        name=owned_capture(name),
                        fields=owned_capture(sorted(allowed)),
                    )
                continue
            expected = FIELDS | ({"defects_json"} if field == "repair_file" else set())
            if not template.is_valid() or set(template.get_identifiers()) != expected:
                raise display_exception(
                    ClassificationError,
                    'template.validation.authoring.placeholders',
                    name=owned_capture(name),
                    fields=owned_capture(sorted(expected)),
                )
    for policy in catalog.authoring:
        key = policy["id"]
        if policy["word_pattern"] not in catalog.patterns:
            raise display_exception(
                ClassificationError,
                'template.validation.authoring.word_pattern',
                rule_id=owned_capture(key),
            )
        if policy["presentation"] not in catalog.presentations:
            raise display_exception(
                ClassificationError,
                'template.validation.authoring.presentation',
                rule_id=owned_capture(key),
            )
        if "heading" in policy["scope"]:
            Pattern(policy["scope"]["heading"], rule_id=key)
        if "match" in policy:
            validate_match(policy["match"], catalog.patterns, key)
        if "short_fragment" in policy:
            validate_match(policy["short_fragment"]["match"], catalog.patterns, key)
        names = [fixture["name"] for fixture in policy["fixtures"]]
        if len(names) != len(set(names)):
            raise display_exception(
                ClassificationError,
                'template.validation.authoring.duplicate_fixture',
                rule_id=owned_capture(key),
            )
        if not any(fixture["units"] for fixture in policy["fixtures"]) or not any(
            not fixture["units"] for fixture in policy["fixtures"]
        ):
            raise display_exception(
                ClassificationError,
                'template.validation.authoring.fixture_polarity',
                rule_id=owned_capture(key),
            )


def validate_authoring_fixtures(catalog):
    from ..markdown.document_api import parse_document
    from .authoring_units import authoring_units

    failures, checked = [], 0
    for policy in catalog.authoring:
        for fixture in policy["fixtures"]:
            checked += 1
            try:
                document = parse_document(fixture["input"].encode("utf-8"),
                                          fixture.get("rel", "fixture/example.md"), catalog=catalog)
                units = authoring_units(document, catalog=catalog, policies=(policy,))
                actual = [[part["text"] for part in unit["parts"] if part["kind"] == "editable"] for unit in units]
                immutable = [part["text"] for unit in units for part in unit["parts"] if part["kind"] == "immutable"]
                if actual != [list(row) for row in fixture["units"]] or immutable != list(fixture["immutable"]):
                    failures.append({"policy": policy["id"], "fixture": fixture["name"],
                                     "actual_units": actual, "actual_immutable": immutable})
            except ValueError as exc:
                failures.append({"policy": policy["id"], "fixture": fixture["name"], "problem": shown_error(exc)})
    return checked, failures
