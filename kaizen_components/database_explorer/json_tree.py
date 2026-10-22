"""A bounded tree over one parsed JSON document: every member is a row with its key, its value, and its type, arrays
are indexed, the first level opens and deeper branches stay collapsed, and a final muted row names the members past
the node limit so a huge document cannot freeze the window."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from .column_kinds import number_text, one_line
from .explorer_text import text

NODE_LIMIT = 500
COLUMN_KEY = 0
COLUMN_VALUE = 1
COLUMN_TYPE = 2


@dataclass
class _Budget:
    limit: int
    used: int = 0


def count_nodes(document: Any) -> int:
    """Every member of the document at any depth; a scalar root has none."""
    if isinstance(document, dict):
        return sum(1 + count_nodes(value) for value in document.values())
    if isinstance(document, list):
        return sum(1 + count_nodes(value) for value in document)
    return 0


def node_text(value: Any) -> tuple[str, str]:
    """The value and type captions of one member; a container shows its member count as its type."""
    if isinstance(value, dict):
        return "", text("kind.json_object", count=len(value))
    if isinstance(value, list):
        return "", text("kind.json_array", count=len(value))
    if value is None:
        return text("inspector.tree.null"), text("inspector.tree.null")
    if isinstance(value, bool):
        return text("inspector.tree.true" if value else "inspector.tree.false"), text("inspector.tree.boolean")
    if isinstance(value, (int, float)):
        return number_text(value), text("inspector.tree.number")
    return one_line(value), text("inspector.tree.string")


def build_tree(widget: QTreeWidget, document: Any, node_limit: int = NODE_LIMIT) -> int:
    """Fill the widget from a parsed object or array and answer the count of members shown."""
    widget.clear()
    widget.setColumnCount(3)
    widget.setHeaderLabels([text("inspector.tree.key"), text("inspector.tree.value"), text("inspector.tree.type")])
    budget = _Budget(node_limit)
    _add_members(widget.invisibleRootItem(), document, budget)
    hidden = count_nodes(document) - budget.used
    if hidden > 0:
        marker = QTreeWidgetItem(widget.invisibleRootItem(), [text("inspector.tree.more", count=hidden), "", ""])
        marker.setDisabled(True)
    widget.expandToDepth(0)
    return budget.used


def _add_members(parent: QTreeWidgetItem, container: Any, budget: _Budget) -> None:
    members = container.items() if isinstance(container, dict) else enumerate(container)
    for key, value in members:
        if budget.used >= budget.limit:
            return
        caption = str(key) if isinstance(container, dict) else text("inspector.tree.index", index=key)
        value_text, type_text = node_text(value)
        item = QTreeWidgetItem(parent, [caption, value_text, type_text])
        if not isinstance(value, (dict, list)) and value is not None:
            item.setToolTip(COLUMN_VALUE, str(value))
        budget.used += 1
        if isinstance(value, (dict, list)):
            _add_members(item, value, budget)
