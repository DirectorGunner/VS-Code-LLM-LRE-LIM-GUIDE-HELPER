"""Windows-first interactive parallax prompt builder with atomically persisted sibling-log state."""

from __future__ import annotations

import os
import re
import sys
import json
import ctypes
import hashlib
import secrets
import subprocess
from ctypes import wintypes
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cache
from pathlib import Path


# Force deterministic Unicode output for Windows terminals and redirected streams.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")
if hasattr(sys.stdin, "reconfigure"):
    # utf-8-sig strips the BOM that Windows shells can prepend to piped input
    sys.stdin.reconfigure(encoding="utf-8-sig")


ENTRY_PATH = Path(__file__).with_name("parallax_prompt_builder.py")
LOG_PATH = ENTRY_PATH.with_suffix(".log")
SCRIPT_DIR = ENTRY_PATH.resolve().parent
SCRIPT_STEM = ENTRY_PATH.stem


def find_repo_root(start: Path) -> Path:
    """Find the repository root by walking upward from a starting folder.

    The script uses this to build default paths that live inside the current
    repo instead of hard-coding one user's machine path.
    """
    for candidate in (start, *start.parents):
        if (candidate / "AGENTS.md").is_file() or (candidate / ".git").exists():
            return candidate
    return start


TOOL_ROOT = find_repo_root(SCRIPT_DIR)

SETTINGS_MARKER = "# ==== SETTINGS (current defaults; rewritten in place by the script) ===="
HISTORY_MARKER = "# ==== RUN HISTORY (append-only; newest last) ===="

SETTING_KEYS = (
    "mode",
    "output_folder",
    "results_log_folder",
    "prompts_given_folder",
    "copy_to_clipboard",
    "backup_mode",
    "backup_folder",
    "art_style",
    "palette",
    "light",
    "matte",
    "canvas",
    "crop_target",
    "groundline_pct",
    "world",
    "mood",
)

DEFAULT_SETTINGS = OrderedDict(
    (
        ("mode", "new panel"),
        ("output_folder", str(TOOL_ROOT / "generation")),
        ("results_log_folder", str(TOOL_ROOT / "user" / "prompt-results-logs")),
        ("prompts_given_folder", str(TOOL_ROOT / "user" / "prompts-given")),
        ("copy_to_clipboard", "yes"),
        ("backup_mode", "ask"),
        ("backup_folder", "user/user-generated-prompts"),
        (
            "art_style",
            "16-bit pixel art: crisp pixel clusters, clean dark outlines, "
            "limited palette of about 24 colors, shapes readable at 50% zoom",
        ),
        (
            "palette",
            "mossy green, deep forest green, warm stone gray, soft purple "
            "accents, golden highlights",
        ),
        ("light", "upper-left"),
        ("matte", "pure white"),
        ("canvas", "16:9"),
        ("crop_target", "21:9"),
        ("groundline_pct", "70"),
        ("world", "bright enchanted ruins in a lush fantasy forest"),
        ("mood", "peaceful, magical, adventurous"),
    )
)

DEFAULT_MUST_CONTAIN = (
    "large leafy trees, ancient stone ruins, broken columns and arches, "
    "stone platforms, lush grass, ivy"
)
DEFAULT_NICE_TO_HAVE = "moss, small flowers, scattered rocks"
DEFAULT_LAYER = "MIDDLE GROUND"
DEFAULT_PANELS_PLANNED = 1
DEFAULT_PANEL_NUMBER = 1
CROP_PROTECTION_PCT = "10"
GREEN_MATTE = "#00FF00"
SKY_FORBIDDEN_DETAIL_WORDS = {
    "arch",
    "arches",
    "branch",
    "branches",
    "bush",
    "bushes",
    "canyon",
    "canyons",
    "cliff",
    "cliffs",
    "column",
    "columns",
    "creek",
    "creeks",
    "flower",
    "flowers",
    "foliage",
    "forest",
    "forests",
    "grass",
    "ground",
    "hill",
    "hills",
    "ivy",
    "lake",
    "lakes",
    "moss",
    "mountain",
    "mountains",
    "plant",
    "plants",
    "platform",
    "platforms",
    "river",
    "rivers",
    "rock",
    "rocks",
    "ruin",
    "ruins",
    "sci",
    "shrub",
    "shrubs",
    "stone",
    "stream",
    "streams",
    "structure",
    "structures",
    "tech",
    "terrain",
    "tree",
    "trees",
    "vine",
    "vines",
    "water",
}

START_MODES = (
    "new panel",
)
CONTINUE_MODES = (
    "extend right",
    "extend left",
)
ALL_ACTIVE_MODES = START_MODES + CONTINUE_MODES
LEGACY_MODES = ALL_ACTIVE_MODES + ("new layer, same world", "tileable panel")
BACKUP_MODES = ("ask", "always", "never")
HISTORY_METADATA_KEYS = ("session", "root", "parent", "pass", "review", "overrides")
PASS_TYPES = ("new", "continue", "rollover")

# Short keys for the first mode question, in the same order as START_MODES.
MODE_KEYS = OrderedDict(
    (
        ("n", "new panel"),
    )
)
CONTINUE_MODE_NUMBER = str(len(START_MODES) + 1)

MODE_DESCRIPTIONS = {
    "new panel": "standalone first panel of a layer",
    "extend right": "continue the accepted panel's right edge",
    "extend left": "continue the accepted panel's left edge",
}

LAYER_RECIPES = OrderedDict(
    (
        (
            "SKY",
            "the sky and atmosphere plane only: visual atmosphere fills the entire "
            "canvas, with no ground, terrain, structures, foliage, water, matte, "
            "or non-sky objects of any kind",
        ),
        (
            "FAR BACKGROUND",
            "the farthest scenery plane: pale, hazy, low-detail silhouettes of "
            "distant mountains and a faint treeline, desaturated as if seen from "
            "far away, floating as a horizontal band on the flat matte, with empty "
            "matte filling everything above and below the silhouettes, with no painted "
            "sky, no sharp detail, no near objects",
        ),
        (
            "BACKGROUND",
            "a mid-distance scenery band: forested hills, cliff faces, far ruins "
            "at moderate detail and slightly muted color, standing on the flat "
            "matte with empty matte above and below, with no painted sky behind it, "
            "no near-ground detail",
        ),
        (
            "MIDDLE GROUND",
            "the main terrain band of the level: ground, stone platforms, trees, "
            "ruins at full detail and full saturation, standing on the flat matte, "
            "with empty matte above the treetops and below the terrain base, as a "
            "single cut-out layer like a sprite sheet, NOT a full scene: no sky, "
            "no horizon, no distant mountains behind the artwork",
        ),
        (
            "FOREGROUND",
            "the nearest decoration strip: oversized grass tufts, leaves, vines, "
            "rocks along the lower part of the frame, bold and rich in color, on "
            "the flat matte; this strip may bleed off the bottom edge; nothing "
            "distant appears behind it",
        ),
    )
)

PROMPT_TEMPLATE = """You are an art director producing ONE production game asset: a single parallax
layer for a side-scrolling 2D game, delivered as exactly one image - no
variations, no extra versions. When you call your image tool, carry every
constraint below into the image prompt; they are requirements, not suggestions.

Do not delete, overwrite, replace, move, or clean up any existing repository
file or generated image. If a path already exists or cleanup seems necessary,
stop and ask the user what to do instead of deleting or replacing anything.

{intro_note}

BRIEF
- Layer: {layer_recipe}
- World: {world}
- Mood: {mood}
- Art style: {art_style}
- Palette: {palette}
- Light: one light source from the {light}; every shadow and highlight
  obeys it across the whole image
{layer_brief}
- Canvas: the widest landscape format you support ({canvas}); I will crop to
  {crop_target} later, so keep important content out of the top and bottom {crop_protection_pct}% of
  the frame.

COMPOSITION
{composition_block}
{composition_extra}
EXCLUDE (hard): text, lettering, numbers, overlaid marks, signature, frame or
border, checkerboard pattern, people, creatures, UI elements{exclude_extra}.

Before rendering, confirm to yourself: {final_check}"""

TILEABLE_BY_LAYER = {
    "SKY": (
        "- Make the sky/atmosphere tile horizontally: color, value, texture, and "
        "any user-requested sky detail continue cleanly across the left and right "
        "edges. No mirrored symmetry."
    ),
    "FAR BACKGROUND": (
        "- Make the distant scenery band tile horizontally: band height, silhouette "
        "shape continuation, and color match across the left and right edges. No "
        "mirrored symmetry."
    ),
    "BACKGROUND": (
        "- Make the mid-distance scenery band tile horizontally: band height, shape "
        "continuation, and color match across the left and right edges. No mirrored "
        "symmetry."
    ),
    "MIDDLE GROUND": (
        "- Make the terrain band tile horizontally: ground height, shape continuation, "
        "and color match across the left and right edges. No mirrored symmetry."
    ),
    "FOREGROUND": (
        "- Make the foreground strip tile horizontally: strip height, shape "
        "continuation, and color match across the left and right edges. No mirrored "
        "symmetry."
    ),
}

NEW_LAYER_SNIPPET = """Same world, new depth plane: now render the Layer Recipe named in the BRIEF
below. Reuse the BRIEF's World, Mood, Art style, Palette, Light, Canvas, and
layer-specific matte or transparency rules exactly as stated below, so the
layers stack into one scene."""

OPENING_MARKER = "==== CUSTOMIZED PROMPT: paste to your image model ===="
CLOSING_MARKER = "==== END CUSTOMIZED PROMPT ===="
FOLLOW_UP_LABEL = "FOLLOW-UP (use after accepting panel 1; attach that panel)"

WORKFLOW_TEMPLATE = """VS CODE WORKFLOW
- Before generating or editing any image, save the exact prompt you received to this absolute local path: {prompt_archive_absolute_path}.
- Verify that the prompt archive file exists and has content before calling the image tool.
- Save or copy the accepted generated panel image to this absolute local path: {panel_absolute_path}.
- If your image tool saves to its own generated-images folder first, copy the accepted image to the image path above and leave the original in place.
{pillow_workflow_line}
- After completing the work, write a Markdown work log to this absolute local path: {results_log_absolute_path}. Put a summary at the top, then list key actions, files changed, verification, whether the prompt archive was saved before image generation, and any unresolved issues."""


@dataclass
class HistoryEntry:
    """Store the values from one prompt-building run.

    Each object becomes one line in the RUN HISTORY section of the sibling
    log. World and mood are recorded per run so earlier world/mood combos can
    be reused with the h command even after the current settings change.
    ``reprint_only`` marks a replay of an existing prompt rather than a new generation.
    """

    timestamp: str
    mode: str
    layer: str
    world: str
    mood: str
    must_contain: str
    nice_to_have: str
    panels_planned: int
    panel_number: int
    session_id: str = ""
    root_id: str = ""
    parent_id: str = ""
    pass_type: str = ""
    review: str = ""
    overrides: str = ""
    reprint_only: bool = False


@dataclass
class ContinueSession:
    """Summarize one resumable panel/layer chain for the continue menu.

    The prompt entry is the newest history line in that chain. The accepted
    entry is the newest line with a matching saved image file. The suggested
    next mode/layer/panel values are previewed before the user accepts or edits
    them. ``status`` is one of ``pending output``, ``active``, ``layer complete``, or ``ambiguous``.
    """

    root_id: str
    latest_entry: HistoryEntry
    latest_index: int
    accepted_entry: HistoryEntry | None
    accepted_index: int | None
    status: str
    next_mode: str
    next_layer: str
    next_panel_number: int
    warnings: list[str]


@dataclass
class PillowStatus:
    """Describe the VS Code workspace Python and Pillow availability."""

    python_path: Path
    python_source: str
    workspace_path: Path | None
    available: bool
    version: str = ""
    message: str = ""
    install_attempted: bool = False
    install_succeeded: bool = False



__all__ = tuple(name for name in globals() if not name.startswith("__"))
