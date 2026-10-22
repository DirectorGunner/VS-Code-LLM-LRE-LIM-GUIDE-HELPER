"""Keep source predecessor claims separate from the available local revision chain."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json

from ..denials import KaizenDenied


def _integrity_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def include_import_origin(conn, record):
    row = conn.execute("SELECT source_path,source_sha256,predecessor_json,provenance_json "
                       "FROM doctrine_import_origin WHERE revision_id=?", (record["id"],)).fetchone()
    if row is None:
        return record
    if record["revision_number"] != 1 or record["previous_revision_id"] is not None:
        raise _integrity_denial("DENIED_RULE_IMPORT_ORIGIN", {
            "required_action": display.text('core.manage.integrity_messages.origin.chain')}, exit_code=2)
    record["predecessor"] = json.loads(row[2])
    record["import_origin"] = {"source_path": row[0], "source_sha256": row[1], "provenance": json.loads(row[3]),
                               "ancestry": "unknown" if record["predecessor"] else "source_root"}
    return record
