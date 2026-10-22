# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/comfyui_workflows into PARTS."""

from .spanish_comfy_recovery import PACK as COMFY_RECOVERY
from .spanish_required_actions import PACK as REQUIRED_ACTIONS

PARTS = (
    COMFY_RECOVERY,
    REQUIRED_ACTIONS,
)
