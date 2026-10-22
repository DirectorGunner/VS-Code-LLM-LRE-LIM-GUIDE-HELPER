"""Focused checks for the explorer text map, theme tokens, and stylesheet: both token sets carry the same keys with
well-formed colours, every font size and weight renders into the stylesheet with emphasis on heavier installed faces
than the body, pixel sizes scale with the font size rounding half up, the stylesheet renders for each set in a process
that never imports PySide6 and leaves no placeholder unfilled, every key the window and the read layer name resolves,
every key the package source hands to text() or spells as a dotted constant exists in the map, and no key resolves to
empty text."""

from __future__ import annotations

import ast
import json
import re
import string
import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

from kaizen_components.database_explorer import explorer_styles, explorer_text, explorer_theme, read_contract

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "kaizen_components" / "database_explorer"
HEADLESS_RENDER = Path(__file__).with_name("render_stylesheet_headless.py")
COLOUR = re.compile(r"^#[0-9a-f]{6}$")
DOTTED_KEY = re.compile(r"^[a-z]+(?:\.[a-z0-9_]+)+$")
KEY_PREFIXES = frozenset(key.split(".")[0] for key in explorer_text.TEXT)
LITERAL_CALL_FLOOR = 100
COLOUR_KEYS = ("window", "panel", "panel_raised", "input", "border", "border_subtle", "text", "text_muted", "accent",
               "accent_foreground", "selection", "hover", "success", "warning", "danger")
WINDOW_KEYS = (
    "window.title", "window.title_with_database", "header.database", "header.engine", "header.size", "header.journal",
    "header.tables", "header.readonly_badge", "header.engine.sqlite", "header.engine.turso", "header.no_database",
    "menu.file", "menu.open", "menu.refresh", "menu.view", "menu.theme", "menu.font_size", "menu.font_weight",
    "menu.font_size_entry", "action.theme_dark", "action.theme_light", "action.jump", "action.retry",
    "catalog.search_placeholder", "catalog.group.tables", "catalog.group.views", "catalog.group.indexes",
    "catalog.group.triggers", "catalog.column.rows", "tab.schema_title", "state.loading", "state.empty",
    "state.empty_filtered", "state.error_title", "filter.placeholder", "filter.chip.equals", "filter.chip.contains",
    "filter.remove_tooltip", "filter.result_count", "footer.total", "footer.loaded", "footer.density",
    "footer.columns", "density.compact", "density.cozy", "density.comfortable", "inspector.title", "inspector.empty",
    "inspector.copy", "inspector.copied", "inspector.copy_json", "inspector.references_in", "inspector.reference",
    "inspector.open_link", "inspector.empty_fields", "inspector.tree.more", "inspector.kind.null",
    "inspector.kind.json", "inspector.kind.long_text", "age.ago", "age.ahead", "age.days",
    "schema.columns", "schema.indexes", "schema.triggers", "schema.ddl", "jump.placeholder", "jump.empty",
    "open.title", "open.engine", "open.accept", "open.cancel", "engine.auto", "engine.choice.sqlite",
    "engine.choice.turso", "copy.cell", "copy.row", "copy.selection", "status.ready", "status.opened",
    "cli.description", "cli.database_path", "cli.theme", "cli.smoke", "cli.refused", "cli.toolkit_missing",
    "status.theme", "status.font_size", "status.font_weight", "status.join", "font.weight.light",
    "font.weight.semilight", "font.weight.regular", "font.weight.semibold", "font.weight.bold", "settings.not_loaded",
    "settings.not_saved", "settings.fault.unreadable", "settings.fault.invalid_json", "settings.fault.not_object",
    "settings.fault.unknown_setting", "settings.fault.missing_setting", "settings.fault.choice",
    "settings.fault.font_size",
)
SAMPLE_FIELDS = {
    "path": "C:/data/kaizen.db", "engine": "sqlite", "reason": "database is locked", "table": "plans",
    "column": "plan_id", "choices": "auto, sqlite, turso", "name": "kaizen.db", "version": "3.49.1", "count": 4,
    "label": "Tables", "value": "p_1", "shown": 10, "total": 20, "loaded": 5, "what": "cell", "length": 900,
    "size": 12, "theme": "dark", "message": "refused", "table_": "", "index": 1, "kind": "table", "type": "TEXT",
    "names": "body, note", "prefix": "plan", "counts": "6 rows", "paging": "keyset paging", "detail": "index of plans",
    "weight": "Bold", "fault": "font_weight is missing", "minimum": 8, "maximum": 20,
}
CONTRAST_PAIRS = (("text", "panel"), ("text", "panel_raised"), ("text_muted", "panel"), ("accent_foreground", "accent"))
CONTRAST_FLOOR = 4.5
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
FONT_WEIGHT = re.compile(r"font-weight: (\d+);")
BODY_SELECTORS = ("QWidget", "QHeaderView::section:vertical")
EMPHASIS_SELECTORS = ('QLabel[role="title"]', 'QLabel[role="section"]', "QHeaderView::section",
                      'QPushButton[accent="true"]', 'QFrame[role="state"] QLabel[role="state-title"]')
STRONG_SELECTORS = ('QLabel[role="badge"]',)
SCALE_CASES = {(22, 10): 22, (22, 20): 44, (22, 8): 18, (15, 11): 17, (5, 9): 5, (14, 13): 18, (28, 20): 56}
BUTTON_METRICS = {8: "padding: 3px 10px; min-height: 16px;", 10: "padding: 4px 12px; min-height: 20px;",
                  20: "padding: 8px 24px; min-height: 40px;"}
SCROLLBAR_WIDTHS = {8: "width: 8px;", 10: "width: 10px;", 20: "width: 20px;"}


def relative_luminance(colour: str) -> float:
    """The relative luminance of one #rrggbb colour on the sRGB curve."""
    channels = []
    for position in (1, 3, 5):
        value = int(colour[position:position + 2], 16) / 255
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(foreground: str, background: str) -> float:
    lighter, darker = sorted((relative_luminance(foreground), relative_luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def rule_weights(rendered: str) -> dict[str, int]:
    """The font weight of every stylesheet rule that sets one, by selector."""
    weights = {}
    for selector, body in RULE.findall(rendered):
        found = FONT_WEIGHT.search(body)
        if found:
            weights[selector.strip()] = int(found.group(1))
    return weights


class ThemeTokenChecks(unittest.TestCase):
    def test_both_token_sets_share_one_key_list_with_well_formed_values(self):
        dark, light = asdict(explorer_theme.DARK), asdict(explorer_theme.LIGHT)
        self.assertEqual(tuple(dark), tuple(light))
        for key in COLOUR_KEYS:
            self.assertRegex(dark[key], COLOUR, key)
            self.assertRegex(light[key], COLOUR, key)
            self.assertNotEqual(dark[key], light[key], key)
        self.assertEqual(tuple(explorer_theme.DARK.colours()), COLOUR_KEYS)
        for tokens in (explorer_theme.DARK, explorer_theme.LIGHT):
            self.assertTrue(tokens.font_family and tokens.monospace_family)
            self.assertLess(tokens.density_compact, tokens.density_cozy)
            self.assertLess(tokens.density_cozy, tokens.density_comfortable)
            self.assertEqual([tokens.row_height(name) for name in explorer_theme.DENSITY_NAMES],
                             [tokens.density_compact, tokens.density_cozy, tokens.density_comfortable])
        self.assertEqual(explorer_theme.tokens_for("dark"), explorer_theme.DARK)
        for name, size, weight in (("sepia", 10, "regular"), ("dark", explorer_theme.FONT_SIZE_MIN - 1, "regular"),
                                   ("dark", explorer_theme.FONT_SIZE_MAX + 1, "regular"), ("dark", 10, "black")):
            with self.assertRaises(LookupError):
                explorer_theme.tokens_for(name, size, weight)

    def test_text_pairs_keep_contrast_in_both_themes(self):
        for tokens in (explorer_theme.DARK, explorer_theme.LIGHT):
            colours = tokens.colours()
            for foreground, background in CONTRAST_PAIRS:
                ratio = contrast_ratio(colours[foreground], colours[background])
                self.assertGreaterEqual(ratio, CONTRAST_FLOOR, f"{tokens.name} {foreground} over {background} {ratio:.2f}")
        self.assertAlmostEqual(contrast_ratio("#ffffff", "#000000"), 21.0, places=1)
        self.assertAlmostEqual(contrast_ratio("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(contrast_ratio("#777777", "#777777"), 1.0, places=3)

    def test_every_font_size_and_weight_renders_with_emphasis_on_heavier_faces(self):
        for size in explorer_theme.FONT_SIZES:
            for name, weight in explorer_theme.FONT_WEIGHTS.items():
                tokens = explorer_theme.tokens_for(explorer_theme.THEME_LIGHT, size, name)
                rendered = explorer_styles.stylesheet(tokens)
                case = f"{size} pt {name}"
                self.assertEqual((tokens.font_size_points, tokens.monospace_size_points, tokens.font_weight),
                                 (size, size, weight), case)
                self.assertIn(f"font-size: {size}pt;\n    font-weight: {weight};", rendered, case)
                self.assertEqual(rule_weights(rendered), {
                    **dict.fromkeys(BODY_SELECTORS, weight),
                    **dict.fromkeys(EMPHASIS_SELECTORS, tokens.emphasis_weight()),
                    **dict.fromkeys(STRONG_SELECTORS, tokens.strong_weight())}, case)
                self.assertGreater(tokens.emphasis_weight(), weight, case)
                self.assertGreaterEqual(tokens.strong_weight(), tokens.emphasis_weight(), case)
                self.assertLessEqual({tokens.emphasis_weight(), tokens.strong_weight()},
                                     set(explorer_theme.FACE_WEIGHTS), case)

    def test_pixel_sizes_scale_with_the_font_size_rounding_half_up(self):
        self.assertEqual({case: explorer_theme.scale(*case) for case in SCALE_CASES}, SCALE_CASES)
        large = explorer_theme.tokens_for(explorer_theme.THEME_DARK, explorer_theme.FONT_SIZE_MAX,
                                          explorer_theme.WEIGHT_BOLD)
        self.assertEqual([large.row_height(name) for name in explorer_theme.DENSITY_NAMES], [44, 56, 68])
        self.assertEqual((large.scaled(14), large.emphasis_weight(), large.strong_weight()), (28, 900, 900))
        regular = explorer_theme.tokens_for(explorer_theme.THEME_DARK)
        self.assertEqual((regular.scaled(14), regular.emphasis_weight(), regular.strong_weight()), (14, 600, 700))
        for size, metrics in BUTTON_METRICS.items():
            rendered = explorer_styles.stylesheet(explorer_theme.tokens_for(explorer_theme.THEME_DARK, size))
            self.assertIn(metrics, rendered, size)
            self.assertIn(SCROLLBAR_WIDTHS[size], rendered, size)
            self.assertNotIn("px 0px;", rendered, size)

    def test_stylesheet_renders_every_colour_and_leaves_no_placeholder(self):
        for tokens in (explorer_theme.DARK, explorer_theme.LIGHT):
            rendered = explorer_styles.stylesheet(tokens)
            self.assertNotIn("{t.", rendered)
            self.assertNotRegex(rendered, r"\{[a-z_]+\}")
            self.assertEqual(rendered.count("{"), rendered.count("}"))
            for key, colour in tokens.colours().items():
                self.assertIn(colour, rendered, key)
            self.assertIn(f"alternate-background-color: {tokens.panel}", rendered)
            self.assertIn("QHeaderView::up-arrow, QHeaderView::down-arrow", rendered)
            self.assertIn(f'font-family: "{tokens.monospace_family}"', rendered)
            for selector in ("QTableView::item", "QTabBar::tab:selected", "QFrame[role=\"chip\"]",
                             "QMenuBar::item", "QMenu::indicator:checked",
                             "QLabel[role=\"badge\"]", "QScrollBar::handle:vertical", "QToolTip",
                             "QSplitter::handle", "QLineEdit:focus", "QLabel[role=\"chip-success\"]",
                             "QLabel[role=\"chip-muted\"]", "QPlainTextEdit[role=\"prose\"]",
                             "QToolButton[role=\"toggle\"]:checked", "QLineEdit[role=\"mono\"]"):
                self.assertIn(selector, rendered, selector)
            self.assertIn(explorer_styles.tint(tokens.success, explorer_styles.CHIP_FILL_ALPHA), rendered)
        self.assertEqual(explorer_styles.tint("#4fc08d", 0.18), "rgba(79, 192, 141, 46)")
        self.assertNotEqual(explorer_styles.stylesheet(explorer_theme.DARK),
                            explorer_styles.stylesheet(explorer_theme.LIGHT))

    def test_stylesheet_renders_in_a_process_without_the_toolkit(self):
        result = subprocess.run([sys.executable, str(HEADLESS_RENDER)], cwd=str(REPO_ROOT), capture_output=True,
                                text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(result.returncode, 0, result.stderr)
        lengths = json.loads(result.stdout)
        self.assertGreater(lengths["dark"], 1000)
        self.assertGreater(lengths["light"], 1000)
        self.assertEqual(lengths["text_keys"], len(explorer_text.TEXT))


class TextMapChecks(unittest.TestCase):
    def test_every_window_and_refusal_key_resolves(self):
        for key in WINDOW_KEYS + read_contract.REFUSAL_KEYS:
            self.assertIn(key, explorer_text.TEXT, key)
            placeholders = self.placeholders(explorer_text.TEXT[key])
            rendered = explorer_text.text(key, **{name: SAMPLE_FIELDS[name] for name in placeholders})
            self.assertTrue(rendered.strip(), key)
            self.assertNotIn("{", rendered, key)

    def test_no_key_is_empty_and_every_placeholder_is_a_known_field(self):
        for key, template in explorer_text.TEXT.items():
            self.assertTrue(template.strip(), key)
            for name in self.placeholders(template):
                self.assertIn(name, SAMPLE_FIELDS, f"{key} names {name}")

    def test_refusal_fields_fill_their_messages(self):
        refusal = read_contract.ReadRefusal(read_contract.REFUSAL_LOCKED, engine="turso", path="x.db",
                                            reason="Locking error")
        self.assertEqual(explorer_text.text(refusal.key, **refusal.fields),
                         "turso could not open x.db because another process holds it: Locking error")
        self.assertEqual(explorer_text.text("refusal.unknown_column", table="plans", column="nope"),
                         "No column named nope in plans.")

    def test_unknown_key_is_refused_loudly(self):
        with self.assertRaises(LookupError):
            explorer_text.text("window.missing")

    def test_every_key_the_package_source_names_exists_in_the_map(self):
        """Every literal handed to text(), every dotted constant with a map prefix, and every f-string prefix resolves."""
        literals: list[str] = []
        prefixes: list[str] = []
        dotted: list[str] = []
        for module in sorted(PACKAGE_ROOT.glob("*.py")):
            found = key_references(module.read_text(encoding="utf-8"))
            literals += found[0]
            prefixes += found[1]
            dotted += found[2]
        self.assertGreater(len(literals), LITERAL_CALL_FLOOR)
        self.assertGreater(len(prefixes), 3)
        self.assertEqual(sorted({key for key in literals + dotted if key not in explorer_text.TEXT}), [])
        for prefix in prefixes:
            self.assertTrue(any(key.startswith(prefix) for key in explorer_text.TEXT), prefix)

    @staticmethod
    def placeholders(template: str) -> list[str]:
        return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def key_references(source: str) -> tuple[list[str], list[str], list[str]]:
    """Literal keys handed to text(...), the constant prefix of every f-string key, and every other dotted string
    constant whose first segment is a text-map prefix, such as the members of a key tuple passed through a variable."""
    tree = ast.parse(source)
    literals: list[str] = []
    prefixes: list[str] = []
    dotted: list[str] = []
    arguments: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and callee_name(node.func) == "text":
            first = node.args[0]
            arguments.add(id(first))
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                literals.append(first.value)
            elif isinstance(first, ast.JoinedStr) and first.values and isinstance(first.values[0], ast.Constant):
                prefixes.append(str(first.values[0].value))
                arguments.update(id(value) for value in first.values)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in arguments:
            if DOTTED_KEY.match(node.value) and node.value.split(".")[0] in KEY_PREFIXES:
                dotted.append(node.value)
    return literals, prefixes, dotted


def callee_name(function: ast.expr) -> str:
    if isinstance(function, ast.Name):
        return function.id
    if isinstance(function, ast.Attribute):
        return function.attr
    return ""


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.explorer_styles",
        "kaizen_components.database_explorer.explorer_text",
        "kaizen_components.database_explorer.explorer_theme",
        "kaizen_components.database_explorer.read_contract",
    ],
    "effect": "subprocess",
}

if __name__ == "__main__":
    unittest.main()
