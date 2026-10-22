"""Offscreen checks for the record inspector over the records fixture: the groups show in order with their members
and the null fields collapse into one line, every kind takes its widget, the JSON tree counts its nodes and marks
the ones past the limit, the toggle switches between the tree and the text, the relative age reads from a fixed
clock, the copy actions write the clipboard, the Open link and the incoming rows emit the reference signal, and the
SQL highlighter colours keywords, strings, and comments from the tokens."""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPlainTextEdit, QTreeWidget  # noqa: E402

from kaizen_components.database_explorer import explorer_theme  # noqa: E402
from kaizen_components.database_explorer.column_kinds import infer_kinds, relative_age  # noqa: E402
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.inspector_pane import InspectorPane, JsonField  # noqa: E402
from kaizen_components.database_explorer.json_tree import build_tree, count_nodes  # noqa: E402
from kaizen_components.database_explorer.read_contract import PageRequest  # noqa: E402
from kaizen_components.database_explorer.record_projection import (  # noqa: E402
    DIRECTION_IN, DIRECTION_OUT, ReferenceEntry, project_row, row_document,
)
from kaizen_components.database_explorer.text_highlighters import JsonHighlighter, SqlHighlighter  # noqa: E402
from tests.database_explorer.explorer_fixture import (  # noqa: E402
    RECORD_COUNT, build_records_fixture, record_digest, scratch_directory,
)

NOW = datetime(2026, 9, 14, 20, 0, 0, tzinfo=timezone.utc)
NESTED = {"a": 1, "b": [True, None, {"c": "deep"}], "d": {"e": 2.5, "f": [1, 2, 3]}, "g": "text"}


def stamp(**delta) -> str:
    from datetime import timedelta

    return (NOW - timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


class InspectorChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        self.engine = SqliteEngine.open(build_records_fixture(self.directory / "records.db"))
        self.addCleanup(self.engine.close)
        self.page = self.engine.read_page(PageRequest("records", page_size=RECORD_COUNT))
        self.kinds = infer_kinds(self.engine.table_schema("records"), self.page.rows)
        self.pane = InspectorPane(explorer_theme.DARK, clock=lambda: NOW)
        self.statuses: list[str] = []
        self.activated: list[tuple[str, str, object]] = []
        self.pane.status_changed.connect(self.statuses.append)
        self.pane.reference_activated.connect(lambda table, column, value: self.activated.append((table, column, value)))

    def entries(self, position: int):
        return project_row(self.page.columns, self.page.rows[position], self.kinds)

    def test_groups_show_in_order_and_null_fields_collapse_into_one_line(self):
        self.pane.show_row("records", self.entries(1), (), "rec_2")
        self.assertEqual(self.pane.groups, ["identity", "state", "time", "content", "numbers", "empty"])
        self.assertEqual([entry.name for entry, _ in self.pane.fields],
                         ["id", "plan_id", "content_hash", "state", "creator_kind", "completed", "is_current",
                          "created_at", "updated_at", "payload_json", "summary", "source_path", "byte_count", "score"])
        self.assertEqual(self.pane.empty_line.text(), "NULL in body, attachment, note")
        self.assertEqual(self.pane.key_label.text(), "rec_2")
        self.assertEqual(self.pane.copy_json_button.text(), "Copy as JSON")
        self.pane.clear()
        self.assertEqual((self.pane.fields, self.pane.groups, self.pane.key_label), ([], [], None))

    def test_every_kind_takes_its_widget(self):
        self.pane.show_row("records", self.entries(9), ())
        widgets = {entry.name: (entry, widget) for entry, widget in self.pane.fields}
        digest = record_digest(10)
        identifier, hash_widget = widgets["id"][1], widgets["content_hash"][1]
        self.assertEqual((identifier.property("role"), identifier.text()), ("mono", f"rec_20260914000010_{digest[:10]}"))
        self.assertEqual((hash_widget.property("role"), hash_widget.text()), ("mono-muted", digest))
        state_chip = widgets["state"][1].findChild(QLabel)
        self.assertEqual((state_chip.text(), state_chip.property("role")), ("draft", "chip-warning"))
        completed = widgets["completed"][1].findChild(QLabel)
        self.assertEqual((completed.text(), completed.property("role")), ("no", "chip-muted"))
        current = widgets["is_current"][1].findChild(QLabel)
        self.assertEqual((current.text(), current.property("role")), ("no", "chip-muted"))
        created = widgets["created_at"][1]
        self.assertEqual((created.findChild(QLineEdit).text(), created.findChild(QLabel).text()),
                         ("2026-09-11 10:10:10 UTC", "3 days ago"))
        self.assertTrue(identifier.isReadOnly() and hash_widget.isReadOnly())
        self.assertIsInstance(widgets["payload_json"][1], JsonField)
        self.assertEqual(widgets["payload_json"][1].node_count, 5)
        summary = widgets["summary"][1]
        self.assertIsInstance(summary, QPlainTextEdit)
        self.assertEqual(summary.property("role"), "prose")
        self.assertEqual(widgets["source_path"][1].property("role"), "mono")
        self.assertEqual(widgets["byte_count"][1].text(), "10,240")
        attachment = [label.text() for label in widgets["attachment"][1].findChildren(QLabel)]
        self.assertEqual(attachment, ["binary, 8 bytes", "hex 0a0a0a0a0a0a0a0a…"])
        self.assertEqual(self.pane.empty_line.text(), "NULL in body, note")
        self.assertEqual(self.pane.groups, ["identity", "state", "time", "content", "numbers", "empty"])

    def test_json_tree_counts_nodes_marks_the_limit_and_opens_one_level(self):
        tree = QTreeWidget()
        self.assertEqual(count_nodes(NESTED), 13)
        self.assertEqual(build_tree(tree, NESTED, 100), 13)
        self.assertEqual(tree.topLevelItemCount(), 4)
        top = [tree.topLevelItem(row) for row in range(4)]
        self.assertEqual([item.text(0) for item in top], ["a", "b", "d", "g"])
        self.assertEqual([item.text(2) for item in top], ["number", "[…] 3 items", "{…} 2 keys", "text"])
        self.assertEqual([top[1].child(row).text(0) for row in range(3)], ["[0]", "[1]", "[2]"])
        self.assertEqual([top[1].child(row).text(1) for row in range(2)], ["true", "null"])
        self.assertEqual(top[1].child(2).child(0).text(1), "deep")
        self.assertTrue(top[1].isExpanded())
        self.assertFalse(top[1].child(2).isExpanded())
        self.assertEqual(build_tree(tree, NESTED, 5), 5)
        self.assertEqual(tree.topLevelItemCount(), 3)
        marker = tree.topLevelItem(2)
        self.assertEqual((marker.text(0), marker.isDisabled()), ("… 8 more nodes not shown", True))
        self.assertEqual(build_tree(tree, [], 5), 0)
        self.assertEqual(tree.topLevelItemCount(), 0)

    def test_toggle_switches_between_tree_and_text(self):
        self.pane.show_row("records", self.entries(1), ())
        field = self.pane.json_fields[0]
        self.assertIs(field.stack.currentWidget(), field.tree)
        self.assertTrue(field.tree_button.isChecked())
        field.text_button.click()
        self.assertIs(field.stack.currentWidget(), field.text_box)
        self.assertTrue(field.text_button.isChecked() and not field.tree_button.isChecked())
        self.assertTrue(field.text_box.toPlainText().startswith('{\n  "index": 2,'))
        field.tree_button.click()
        self.assertIs(field.stack.currentWidget(), field.tree)
        self.pane.set_tokens(explorer_theme.LIGHT)
        self.assertIs(self.pane.tokens, explorer_theme.LIGHT)

    def test_relative_age_reads_from_a_fixed_clock(self):
        self.assertEqual(relative_age(stamp(seconds=30), NOW), "just now")
        self.assertEqual(relative_age(stamp(minutes=1), NOW), "1 minute ago")
        self.assertEqual(relative_age(stamp(minutes=5), NOW), "5 minutes ago")
        self.assertEqual(relative_age(stamp(hours=1), NOW), "1 hour ago")
        self.assertEqual(relative_age(stamp(hours=3, minutes=20), NOW), "3 hours ago")
        self.assertEqual(relative_age(stamp(days=1), NOW), "1 day ago")
        self.assertEqual(relative_age(stamp(days=12), NOW), "12 days ago")
        self.assertEqual(relative_age(stamp(days=45), NOW), "1 month ago")
        self.assertEqual(relative_age(stamp(days=100), NOW), "3 months ago")
        self.assertEqual(relative_age(stamp(days=400), NOW), "1 year ago")
        self.assertEqual(relative_age(stamp(days=800), NOW), "2 years ago")
        self.assertEqual(relative_age(stamp(hours=-2), NOW), "in 2 hours")
        self.assertEqual(relative_age("2026-09-14 19:00:00", NOW), "1 hour ago")
        self.assertEqual(relative_age("2026-09-14T21:00:00+02:00", NOW), "1 hour ago")
        self.assertEqual(relative_age("2026-09-14", NOW.replace(tzinfo=None)), "20 hours ago")
        self.assertEqual((relative_age("soon", NOW), relative_age(None, NOW), relative_age(12, NOW)), ("", "", ""))

    def test_copy_actions_write_the_clipboard(self):
        entries = self.entries(1)
        self.pane.show_row("records", entries, ())
        clipboard = QApplication.clipboard()
        card = self.pane.fields[0][1].parentWidget()
        copy_buttons = [button for button in card.findChildren(type(self.pane.copy_json_button)) if button.text() == "Copy"]
        self.assertEqual(len(copy_buttons), 1)
        copy_buttons[0].click()
        self.assertEqual((clipboard.text(), self.statuses[-1]), (entries[0].value, "Copied value"))
        self.pane.copy_json_button.click()
        self.assertEqual(json.loads(clipboard.text()), row_document(entries))
        self.assertEqual(self.statuses[-1], "Copied row as JSON")

    def test_open_link_and_incoming_rows_emit_the_reference_signal(self):
        entries = self.entries(1)
        plan_id = entries[1].value
        references = (ReferenceEntry(DIRECTION_OUT, "plans", "id", plan_id, 1, "plan_id"),
                      ReferenceEntry(DIRECTION_IN, "tasks", "record_id", entries[0].value, 4, "id"))
        self.pane.show_row("records", entries, references)
        self.assertEqual([button.text() for button in self.pane.reference_buttons],
                         ["→ plans.id", f"tasks.record_id = {entries[0].value}"])
        self.assertEqual([label.text() for label in self.pane.reference_counts], ["1 rows", "4 rows"])
        self.assertEqual(self.pane.reference_buttons[0].toolTip(), f"Open plans filtered to id = {plan_id}")
        self.pane.reference_buttons[0].click()
        self.pane.reference_buttons[1].click()
        self.assertEqual(self.activated, [("plans", "id", plan_id), ("tasks", "record_id", entries[0].value)])
        self.pane.show_row("records", entries, ())
        self.assertEqual(self.pane.reference_buttons, [])

    def test_highlighters_colour_from_the_tokens(self):
        document = QTextDocument("CREATE TABLE t(a TEXT CHECK (a IN ('x'))) -- note")
        highlighter = SqlHighlighter(document, explorer_theme.DARK)
        self.assertEqual(colour_at(document, 0), explorer_theme.DARK.accent)
        self.assertEqual(colour_at(document, 36), explorer_theme.DARK.success)
        self.assertEqual(colour_at(document, 44), explorer_theme.DARK.text_muted)
        self.assertIsNone(colour_at(document, 13))
        highlighter.set_tokens(explorer_theme.LIGHT)
        self.assertEqual(colour_at(document, 0), explorer_theme.LIGHT.accent)
        json_document = QTextDocument('{"key": [1, true]}')
        JsonHighlighter(json_document, explorer_theme.DARK)
        self.assertEqual(colour_at(json_document, 1), explorer_theme.DARK.accent)
        self.assertEqual(colour_at(json_document, 9), explorer_theme.DARK.warning)
        self.assertEqual(colour_at(json_document, 12), explorer_theme.DARK.danger)


def colour_at(document: QTextDocument, position: int) -> str | None:
    """The foreground colour name the highlighter set over one character, or None when unformatted."""
    block = document.findBlock(position)
    offset = position - block.position()
    for span in block.layout().formats():
        if span.start <= offset < span.start + span.length:
            return QColor(span.format.foreground().color()).name()
    return None


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.inspector_pane",
        "kaizen_components.database_explorer.json_tree",
        "kaizen_components.database_explorer.text_highlighters",
        "kaizen_components.database_explorer.column_kinds",
        "kaizen_components.database_explorer.record_projection",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
