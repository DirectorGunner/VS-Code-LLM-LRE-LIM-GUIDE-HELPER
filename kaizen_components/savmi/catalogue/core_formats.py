"""Explicit formatted consumers in the core message namespace, one module per key family."""

from .core_formats_area import CORE_AREA_FORMAT_KEYS
from .core_formats_family import CORE_FAMILY_FORMAT_KEYS
from .core_formats_field import CORE_FIELD_FORMAT_KEYS
from .core_formats_flag import CORE_FLAG_FORMAT_KEYS
from .core_formats_graph import CORE_GRAPH_FORMAT_KEYS
from .core_formats_manage import CORE_MANAGE_FORMAT_KEYS
from .core_formats_runtime import CORE_RUNTIME_FORMAT_KEYS
from .core_formats_savmi import CORE_SAVMI_FORMAT_KEYS
from .core_formats_scope import CORE_SCOPE_FORMAT_KEYS
from .core_formats_shared_residual import CORE_SHARED_RESIDUAL_FORMAT_KEYS
from .core_formats_verb import CORE_VERB_FORMAT_KEYS
from .core_formats_verify import CORE_VERIFY_FORMAT_KEYS

CORE_FORMAT_KEYS = frozenset().union(
    CORE_AREA_FORMAT_KEYS,
    CORE_FAMILY_FORMAT_KEYS,
    CORE_FIELD_FORMAT_KEYS,
    CORE_FLAG_FORMAT_KEYS,
    CORE_GRAPH_FORMAT_KEYS,
    CORE_MANAGE_FORMAT_KEYS,
    CORE_RUNTIME_FORMAT_KEYS,
    CORE_SAVMI_FORMAT_KEYS,
    CORE_SCOPE_FORMAT_KEYS,
    CORE_SHARED_RESIDUAL_FORMAT_KEYS,
    CORE_VERB_FORMAT_KEYS,
    CORE_VERIFY_FORMAT_KEYS,
)
