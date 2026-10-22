# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/comfyui_workflows into PARTS."""

from .english_comfy_recovery import PACK as COMFY_RECOVERY
from .english_required_actions import PACK as REQUIRED_ACTIONS

PARTS = (
    COMFY_RECOVERY,
    REQUIRED_ACTIONS,
)
