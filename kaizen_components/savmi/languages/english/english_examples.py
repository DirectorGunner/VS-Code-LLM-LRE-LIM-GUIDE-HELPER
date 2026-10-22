# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English example command templates shared by every family."""

from __future__ import annotations

PACK: dict[str, str] = {
    "example.payload": "kaizen.py {family} {area} {verb} {flag_input_json} request.json {flag_output_json}",
    "example.payload.identified": "kaizen.py {family} {area} {verb} {flag_id} {identifier} {flag_input_json} request.json {flag_output_json}",
    "example.search": "kaizen.py {family} {area} {verb} {flag_query} \"topic\" {flag_output_json}",
    "example.return": "kaizen.py {family} {area} {verb} {flag_id} {identifier} {flag_output_json}",
    "example.bare": "kaizen.py {family} {area} {verb} {flag_output_json}",
}
