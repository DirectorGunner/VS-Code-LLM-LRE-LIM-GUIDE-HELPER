# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for savmi: examples."""

from __future__ import annotations

PACK: dict[str, str] = {'example.payload': 'kaizen.py {family} {area} {verb} {flag_input_json} request.json {flag_output_json}',
 'example.payload.identified': 'kaizen.py {family} {area} {verb} {flag_id} {identifier} {flag_input_json} request.json {flag_output_json}',
 'example.search': 'kaizen.py {family} {area} {verb} {flag_query} "tema" {flag_output_json}',
 'example.return': 'kaizen.py {family} {area} {verb} {flag_id} {identifier} {flag_output_json}',
 'example.bare': 'kaizen.py {family} {area} {verb} {flag_output_json}'}
