# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components into PARTS."""

from .english_evidence import PACK as EVIDENCE
from .english_help import PACK as HELP
from .english_core import PACK as CORE
from .english_intake import PACK as INTAKE


from .english_reports import PACK as REPORTS
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS

PARTS = (
    REPORTS,
    EVIDENCE,
    HELP,
    CORE,
    INTAKE,
    REQUIRED_ACTIONS,
    ANSWERS,
)
