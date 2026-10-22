"""The two theme token sets of the explorer window, dark and light, sharing one key list by construction, and the font
size and font weight every token set can take.

Every colour is written here as this project's own value. Fonts name one family each with the size in points, the body
text carries one weight, and the three densities are grid row heights in pixels at the default font size. A widget reads
colours only from the active token set, and a pixel size that holds or lays out text scales with the chosen font size.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

THEME_DARK = "dark"
THEME_LIGHT = "light"
THEME_NAMES = (THEME_DARK, THEME_LIGHT)
DENSITY_COMPACT = "compact"
DENSITY_COZY = "cozy"
DENSITY_COMFORTABLE = "comfortable"
DENSITY_NAMES = (DENSITY_COMPACT, DENSITY_COZY, DENSITY_COMFORTABLE)
FONT_SIZE_MIN = 8
FONT_SIZE_MAX = 20
FONT_SIZE_DEFAULT = 10
FONT_SIZES = tuple(range(FONT_SIZE_MIN, FONT_SIZE_MAX + 1))
WEIGHT_LIGHT = "light"
WEIGHT_SEMILIGHT = "semilight"
WEIGHT_REGULAR = "regular"
WEIGHT_SEMIBOLD = "semibold"
WEIGHT_BOLD = "bold"
FONT_WEIGHTS = {WEIGHT_LIGHT: 300, WEIGHT_SEMILIGHT: 350, WEIGHT_REGULAR: 400, WEIGHT_SEMIBOLD: 600, WEIGHT_BOLD: 700}
FONT_WEIGHT_NAMES = tuple(FONT_WEIGHTS)
# The weights Segoe UI installs a face for, lightest first; the last is Black.
FACE_WEIGHTS = (300, 350, 400, 600, 700, 900)
EMPHASIS_STEPS = 1
STRONG_STEPS = 2


def scale(pixels: int, size_points: int) -> int:
    """A pixel size laid out for the default font size, at size_points: pixels times size_points over the default,
    rounded half up."""
    return (2 * pixels * size_points + FONT_SIZE_DEFAULT) // (2 * FONT_SIZE_DEFAULT)


def heavier_face(weight: int, steps: int) -> int:
    """The installed face weight the given number of faces above weight, never above the heaviest face."""
    position = FACE_WEIGHTS.index(weight)
    return FACE_WEIGHTS[min(position + steps, len(FACE_WEIGHTS) - 1)]


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    window: str
    panel: str
    panel_raised: str
    input: str
    border: str
    border_subtle: str
    text: str
    text_muted: str
    accent: str
    accent_foreground: str
    selection: str
    hover: str
    success: str
    warning: str
    danger: str
    font_family: str
    monospace_family: str
    font_size_points: int
    monospace_size_points: int
    font_weight: int
    density_compact: int
    density_cozy: int
    density_comfortable: int

    def scaled(self, pixels: int) -> int:
        """A pixel size laid out for the default font size, at this token set's font size."""
        return scale(pixels, self.font_size_points)

    def emphasis_weight(self) -> int:
        """The weight of headings, section captions, header sections, and accent buttons: one face above the body."""
        return heavier_face(self.font_weight, EMPHASIS_STEPS)

    def strong_weight(self) -> int:
        """The weight of badges: two faces above the body, at most the heaviest face."""
        return heavier_face(self.font_weight, STRONG_STEPS)

    def row_height(self, density: str) -> int:
        """The grid row height for one density name at this token set's font size."""
        heights = {DENSITY_COMPACT: self.density_compact, DENSITY_COZY: self.density_cozy,
                   DENSITY_COMFORTABLE: self.density_comfortable}
        return self.scaled(heights[density])

    def colours(self) -> dict[str, str]:
        """Every colour token by name, for a palette or a test."""
        return {key: value for key, value in asdict(self).items() if isinstance(value, str) and value.startswith("#")}


DARK = ThemeTokens(
    name=THEME_DARK,
    window="#1b1d21",
    panel="#22252a",
    panel_raised="#2a2e34",
    input="#16181c",
    border="#3a3f47",
    border_subtle="#2e3339",
    text="#e6e9ee",
    text_muted="#9aa3ae",
    accent="#6ea8fe",
    accent_foreground="#0b1220",
    selection="#2f4a73",
    hover="#262b32",
    success="#4fc08d",
    warning="#e0a83a",
    danger="#ef6b73",
    font_family="Segoe UI",
    monospace_family="Consolas",
    font_size_points=FONT_SIZE_DEFAULT,
    monospace_size_points=FONT_SIZE_DEFAULT,
    font_weight=FONT_WEIGHTS[WEIGHT_REGULAR],
    density_compact=22,
    density_cozy=28,
    density_comfortable=34,
)

LIGHT = ThemeTokens(
    name=THEME_LIGHT,
    window="#f4f5f7",
    panel="#ffffff",
    panel_raised="#f8f9fb",
    input="#ffffff",
    border="#d5d9e0",
    border_subtle="#e8ebef",
    text="#1f2328",
    text_muted="#6b7480",
    accent="#2f6fdf",
    accent_foreground="#ffffff",
    selection="#dbe7fb",
    hover="#eef1f5",
    success="#1f8f5b",
    warning="#b7791f",
    danger="#c4383f",
    font_family="Segoe UI",
    monospace_family="Consolas",
    font_size_points=FONT_SIZE_DEFAULT,
    monospace_size_points=FONT_SIZE_DEFAULT,
    font_weight=FONT_WEIGHTS[WEIGHT_REGULAR],
    density_compact=22,
    density_cozy=28,
    density_comfortable=34,
)

THEMES = {THEME_DARK: DARK, THEME_LIGHT: LIGHT}


def tokens_for(name: str, font_size: int = FONT_SIZE_DEFAULT, font_weight: str = WEIGHT_REGULAR) -> ThemeTokens:
    """The token set for one theme name at one font size, used for both families, and one font weight name; an
    unknown name, size, or weight is a programming error."""
    if name not in THEMES:
        raise LookupError(f"explorer theme unknown: {name}")
    if font_size not in FONT_SIZES:
        raise LookupError(f"explorer font size unknown: {font_size}")
    if font_weight not in FONT_WEIGHTS:
        raise LookupError(f"explorer font weight unknown: {font_weight}")
    return replace(THEMES[name], font_size_points=font_size, monospace_size_points=font_size,
                   font_weight=FONT_WEIGHTS[font_weight])
