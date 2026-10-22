# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English example command templates of the scope family."""

from __future__ import annotations

PACK: dict[str, str] = {
    "example.answer.unanswered": "kaizen.py {family} {area} {verb}",
    "example.unanswered_outputfile": "kaizen.py {family} {area} {verb} {flag_outputfile} 10 {current}",
    "example.transcript": "kaizen.py {family} {area} {verb} {flag_yt} <video-id-or-url> {flag_output_json}",
}
