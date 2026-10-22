# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/transcriptor into PARTS."""

from .spanish_transcript_messages import PACK as TRANSCRIPT_MESSAGES
from .spanish_answers import PACK as ANSWERS

PARTS = (
    TRANSCRIPT_MESSAGES,
    ANSWERS,
)
