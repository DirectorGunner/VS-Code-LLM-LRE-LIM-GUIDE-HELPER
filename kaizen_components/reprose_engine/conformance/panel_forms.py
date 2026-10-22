"""Accessible inputs, operation buttons and candidate inspection for the conformance page of the shown campaign."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QSplitter, QTreeWidget, QVBoxLayout)

from .texts import text

# The operation buttons of each group, in their order: the steps, evidence, approval and deployment, and creation.
STEPS = ("start", "status", "outputs")
EVIDENCE = ("import_evidence", "capture_evidence", "evidence")
DEPLOY = ("preview", "approve", "deploy", "deploy_all", "cancel")
CREATE = ("create",)


def _button(key, action):
    button = QPushButton(text(key))
    button.setAccessibleName(text(key))
    button.clicked.connect(action)
    return button


def _operations(panel, layout, keys):
    row = QHBoxLayout()
    for key in keys:
        button = _button(key, lambda _checked=False, operation=key: panel.dispatch(operation))
        row.addWidget(button)
        panel.buttons[key] = button
    row.addStretch(1)
    layout.addLayout(row)


def _line(panel, form, key, browse=None):
    entry = QLineEdit()
    entry.setAccessibleName(text(key))
    panel.lines[key] = entry
    if browse is None:
        form.addRow(text(key), entry)
        return
    row = QHBoxLayout()
    row.addWidget(entry, 1)
    button = _button("browse", browse)
    button.setAccessibleName(f"{text('browse')} {text(key)}")
    row.addWidget(button)
    panel.input_buttons.append(button)
    form.addRow(text(key), row)


def _text(panel, form, key, height):
    entry = QPlainTextEdit()
    entry.setMaximumHeight(height)
    entry.setAccessibleName(text(key))
    panel.texts[key] = entry
    form.addRow(text(key), entry)


def _group(layout, key):
    group = QGroupBox(text(key))
    inner = QVBoxLayout(group)
    layout.addWidget(group)
    return inner


def build_forms(panel):
    layout = QVBoxLayout(panel)
    heading = QLabel(text("title"))
    heading.setObjectName("Title")
    layout.addWidget(heading)
    description = QLabel(text("page_help"))
    description.setWordWrap(True)
    layout.addWidget(description)
    panel.buttons, panel.lines, panel.texts = {}, {}, {}
    panel.campaign_label = QLabel(text("no_campaign"))
    panel.campaign_label.setTextFormat(Qt.TextFormat.PlainText)
    panel.campaign_label.setWordWrap(True)
    panel.campaign_label.setAccessibleName(text("campaign"))
    layout.addWidget(panel.campaign_label)
    _operations(panel, _group(layout, "steps_title"), STEPS)
    evidence = _group(layout, "evidence_title")
    form = QFormLayout()
    _line(panel, form, "evidence_file", panel.choose_evidence)
    _text(panel, form, "evidence_urls", 76)
    evidence.addLayout(form)
    _operations(panel, evidence, EVIDENCE)
    deploy = _group(layout, "deploy_title")
    form = QFormLayout()
    _line(panel, form, "target", panel.choose_target)
    _text(panel, form, "words", 60)
    deploy.addLayout(form)
    _operations(panel, deploy, DEPLOY)
    create = _group(layout, "create_title")
    form = QFormLayout()
    _line(panel, form, "source", panel.choose_source)
    _line(panel, form, "name")
    _line(panel, form, "skill")
    create.addLayout(form)
    _operations(panel, create, CREATE)
    panel.status = QLabel(text("idle"))
    panel.status.setTextFormat(Qt.TextFormat.PlainText)
    panel.status.setWordWrap(True)
    panel.status.setAccessibleName(text("status"))
    layout.addWidget(panel.status)
    panel.outputs = QTreeWidget()
    panel.outputs.setHeaderLabels([text("path"), text("changes"), text("lines")])
    panel.outputs.setColumnWidth(0, 360)
    panel.outputs.setColumnWidth(1, 140)
    panel.outputs.setColumnWidth(2, 65)
    panel.outputs.setAccessibleName(text("outputs"))
    panel.outputs.itemSelectionChanged.connect(panel.show_output)
    panel.details = QPlainTextEdit()
    panel.details.setReadOnly(True)
    panel.details.setAccessibleName(text("details"))
    panel.details.setPlaceholderText(text("no_candidate"))
    splitter = QSplitter(Qt.Orientation.Horizontal)
    splitter.addWidget(panel.outputs)
    splitter.addWidget(panel.details)
    layout.addWidget(splitter, 1)
