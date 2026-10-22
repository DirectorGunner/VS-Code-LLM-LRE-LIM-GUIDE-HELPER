"""Validate the documented JSON-schema subset without executing template content."""
from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from collections.abc import Mapping
from .bounded_regex import ClassificationError


def validate(value, schema: Mapping, *, location: str, root: Mapping | None = None, depth: int = 0):
    root = root or schema
    if depth > 24:
        raise display_exception(ClassificationError, 'template.validation.schema.depth', location=owned_capture(location))
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return validate(value, target, location=location, root=root, depth=depth + 1)
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
    expected = schema.get("type")
    if expected and type(value) is not kinds[expected]:
        raise display_exception(
            ClassificationError,
            'template.validation.schema.type',
            location=owned_capture(location),
            expected=owned_capture(expected),
        )
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        raise display_exception(
            ClassificationError,
            'template.validation.schema.enum',
            location=owned_capture(location),
            values=owned_capture(schema['enum']),
        )
    if isinstance(value, dict):
        required = set(schema.get("required", ())) - value.keys()
        if required:
            raise display_exception(
                ClassificationError,
                'template.validation.schema.required',
                location=owned_capture(location),
                fields=owned_capture(sorted(required)),
            )
        properties = schema.get("properties", {})
        for key, child in value.items():
            definition = properties.get(key, schema.get("additionalProperties", {}))
            if definition is False:
                raise display_exception(
                    ClassificationError,
                    'template.validation.schema.unknown',
                    location=owned_capture(location),
                    field=owned_capture(key),
                )
            if isinstance(definition, dict):
                validate(child, definition, location=f"{location}.{key}", root=root, depth=depth + 1)
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 10000):
            raise display_exception(ClassificationError, 'template.validation.schema.items', location=owned_capture(location))
        for index, child in enumerate(value):
            validate(child, schema.get("items", {}), location=f"{location}[{index}]", root=root, depth=depth + 1)
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 262144):
            raise display_exception(ClassificationError, 'template.validation.schema.length', location=owned_capture(location))
    elif type(value) is int:
        if not schema.get("minimum", value) <= value <= schema.get("maximum", value):
            raise display_exception(ClassificationError, 'template.validation.schema.bounds', location=owned_capture(location))
