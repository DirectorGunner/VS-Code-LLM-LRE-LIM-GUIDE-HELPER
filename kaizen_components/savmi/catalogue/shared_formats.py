"""Explicit formatted consumers outside the core, runtime, and campaign format modules, one module per key family."""

from .shared_formats_area import SHARED_AREA_FORMAT_KEYS
from .shared_formats_campaign import SHARED_CAMPAIGN_FORMAT_KEYS
from .shared_formats_choice import SHARED_CHOICE_FORMAT_KEYS
from .shared_formats_core import SHARED_CORE_FORMAT_KEYS
from .shared_formats_daemon import SHARED_DAEMON_FORMAT_KEYS
from .shared_formats_delegation import SHARED_DELEGATION_FORMAT_KEYS
from .shared_formats_deny import SHARED_DENY_FORMAT_KEYS
from .shared_formats_doc import SHARED_DOC_FORMAT_KEYS
from .shared_formats_engine import SHARED_ENGINE_FORMAT_KEYS
from .shared_formats_error import SHARED_ERROR_FORMAT_KEYS
from .shared_formats_evidence import SHARED_EVIDENCE_FORMAT_KEYS
from .shared_formats_example import SHARED_EXAMPLE_FORMAT_KEYS
from .shared_formats_family import SHARED_FAMILY_FORMAT_KEYS
from .shared_formats_field import SHARED_FIELD_FORMAT_KEYS
from .shared_formats_flag import SHARED_FLAG_FORMAT_KEYS
from .shared_formats_help import SHARED_HELP_FORMAT_KEYS
from .shared_formats_lab import SHARED_LAB_FORMAT_KEYS
from .shared_formats_language_map import SHARED_LANGUAGE_MAP_FORMAT_KEYS
from .shared_formats_operation import SHARED_OPERATION_FORMAT_KEYS
from .shared_formats_prompt import SHARED_PROMPT_FORMAT_KEYS
from .shared_formats_provider import SHARED_PROVIDER_FORMAT_KEYS
from .shared_formats_reference import SHARED_REFERENCE_FORMAT_KEYS
from .shared_formats_reprose import SHARED_REPROSE_FORMAT_KEYS
from .shared_formats_runtime import SHARED_RUNTIME_FORMAT_KEYS
from .shared_formats_template import SHARED_TEMPLATE_FORMAT_KEYS
from .shared_formats_unanswered import SHARED_UNANSWERED_FORMAT_KEYS
from .shared_formats_verb import SHARED_VERB_FORMAT_KEYS

SHARED_FORMAT_KEYS = frozenset().union(
    SHARED_AREA_FORMAT_KEYS,
    SHARED_CAMPAIGN_FORMAT_KEYS,
    SHARED_CHOICE_FORMAT_KEYS,
    SHARED_CORE_FORMAT_KEYS,
    SHARED_DAEMON_FORMAT_KEYS,
    SHARED_DELEGATION_FORMAT_KEYS,
    SHARED_DENY_FORMAT_KEYS,
    SHARED_DOC_FORMAT_KEYS,
    SHARED_ENGINE_FORMAT_KEYS,
    SHARED_ERROR_FORMAT_KEYS,
    SHARED_EVIDENCE_FORMAT_KEYS,
    SHARED_EXAMPLE_FORMAT_KEYS,
    SHARED_FAMILY_FORMAT_KEYS,
    SHARED_FIELD_FORMAT_KEYS,
    SHARED_FLAG_FORMAT_KEYS,
    SHARED_HELP_FORMAT_KEYS,
    SHARED_LAB_FORMAT_KEYS,
    SHARED_LANGUAGE_MAP_FORMAT_KEYS,
    SHARED_OPERATION_FORMAT_KEYS,
    SHARED_PROMPT_FORMAT_KEYS,
    SHARED_PROVIDER_FORMAT_KEYS,
    SHARED_REFERENCE_FORMAT_KEYS,
    SHARED_REPROSE_FORMAT_KEYS,
    SHARED_RUNTIME_FORMAT_KEYS,
    SHARED_TEMPLATE_FORMAT_KEYS,
    SHARED_UNANSWERED_FORMAT_KEYS,
    SHARED_VERB_FORMAT_KEYS,
)
