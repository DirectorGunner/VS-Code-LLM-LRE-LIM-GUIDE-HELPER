# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/transcriptor into PARTS."""

from .english_transcript_messages import PACK as TRANSCRIPT_MESSAGES
from .english_answers import PACK as ANSWERS

PARTS = (
    TRANSCRIPT_MESSAGES,
    ANSWERS,
)
