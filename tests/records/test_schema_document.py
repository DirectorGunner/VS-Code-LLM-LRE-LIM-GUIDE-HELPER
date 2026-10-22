"""docs/DB_SCHEMA_KAIZEN.md is a projection of the declarations: every table the DDL creates is a heading,
every declared reference is a row, the stamp carries the DDL hash, and a written rendering reports no drift."""

import os
import re
import unittest
from pathlib import Path

from kaizen_components import db_schema
from kaizen_components.manage import schema_doc

_CREATED = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?(\w+)", re.I)


class SchemaDocumentChecks(unittest.TestCase):
    def test_every_created_table_and_declared_reference_is_projected(self):
        rendered = schema_doc.render()
        created = {name for statement in db_schema.DDL for name in _CREATED.findall(statement)}
        headings = re.findall(r"^### `(\w+)`$", rendered, re.M)
        self.assertEqual(sorted(headings), sorted(created))
        self.assertIn(f"Tables: {len(created)}.", rendered)
        self.assertIn(f"### Declared references ({len(db_schema.REFERENCES)})", rendered)
        for child, column, parent, parent_column in db_schema.REFERENCES:
            self.assertIn(f"| `{child}` | `{column}` | `{parent}` | `{parent_column}` |", rendered)
        self.assertIn(f"DDL SHA-256 `{db_schema.ddl_sha256()}`", rendered)
        self.assertEqual(rendered, schema_doc.render())
        self.assertTrue(rendered.endswith("\n") and "\r" not in rendered)

    def test_write_settles_the_drift_report(self):
        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "schema_document"
        (root / "docs").mkdir(parents=True)
        absent = schema_doc.report(root)
        self.assertEqual((absent["present"], absent["drift"]), (False, True))
        written = schema_doc.write(root)
        self.assertEqual((written["written"], written["changed"], written["drift"]), (True, True, False))
        self.assertEqual((root / schema_doc.DOCUMENT).read_bytes(), schema_doc.render().encode("utf-8"))
        self.assertFalse(schema_doc.report(root)["drift"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.db_schema", "kaizen_components.manage.schema_doc"],
    "effect": "filesystem",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
