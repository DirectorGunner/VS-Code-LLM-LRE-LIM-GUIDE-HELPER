# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components into PARTS."""

from .spanish_evidence import PACK as EVIDENCE
from .spanish_help import PACK as HELP
from .spanish_core import PACK as CORE
from .spanish_intake import PACK as INTAKE


from .spanish_reports import PACK as REPORTS
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS

PARTS = (
    REPORTS,
    EVIDENCE,
    HELP,
    CORE,
    INTAKE,
    REQUIRED_ACTIONS,
    ANSWERS,
)
