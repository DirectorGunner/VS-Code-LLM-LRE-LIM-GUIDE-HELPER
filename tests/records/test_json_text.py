"""The JSON writer writes every character as itself: json_text keeps accents, dashes and braces, write_json puts
the document in a file as UTF-8 with LF line ends and a final newline, and print_json escapes only on a stream
whose encoding cannot carry a character."""

from contextlib import redirect_stdout
import io
import json
import tempfile
import unittest
from pathlib import Path

from kaizen_components import json_text as writer

DOCUMENT = {"título": "Año {ñ} — 2026", "items": ["árbol", {"b": None, "a": True}], "n": 1.5}


class JsonTextChecks(unittest.TestCase):
    def test_json_text_keeps_every_character_and_honors_indent_and_sort_keys(self):
        text = writer.json_text(DOCUMENT)
        self.assertNotIn("\\u", text)
        self.assertIn('"título": "Año {ñ} — 2026"', text)
        self.assertEqual(json.loads(text), DOCUMENT)
        self.assertEqual(writer.json_text({"b": 1, "a": 2}, sort_keys=True), '{"a": 2, "b": 1}')
        self.assertEqual(writer.json_text({"a": [1]}, indent=2), '{\n  "a": [\n    1\n  ]\n}')
        self.assertEqual(writer.json_text({"a": [1, "ñ"]}, separators=(",", ":")), '{"a":[1,"ñ"]}')
        self.assertEqual(writer.json_text({"p": Path("x")}, default=str), '{"p": "x"}')
        with self.assertRaises(TypeError):
            writer.json_text({"a": 1}, ensure_ascii=True)

    def test_write_json_writes_utf8_lf_with_a_final_newline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "document.json"
            writer.write_json(path, DOCUMENT)
            raw = path.read_bytes()
            self.assertTrue(raw.endswith(b"}\n"))
            self.assertNotIn(b"\r", raw)
            self.assertNotIn(b"\\u", raw)
            self.assertEqual(json.loads(raw.decode("utf-8")), DOCUMENT)
            self.assertEqual(raw.decode("utf-8"), writer.json_text(DOCUMENT, indent=2) + "\n")
            writer.write_json(path, {"a": 1}, indent=None, sort_keys=True)
            self.assertEqual(path.read_bytes(), b'{"a": 1}\n')

    def test_print_json_prints_characters_on_a_utf8_stream_and_codes_elsewhere(self):
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        writer.print_json(DOCUMENT, file=stream, indent=None)
        stream.seek(0)
        self.assertEqual(stream.read(), writer.json_text(DOCUMENT) + "\n")
        narrow = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        wide = {**DOCUMENT, "arrow": "a → b"}
        writer.print_json(wide, file=narrow, indent=None)
        narrow.seek(0)
        printed = narrow.read()
        self.assertIn("\\u2192", printed)
        self.assertNotIn("→", printed)
        self.assertEqual(json.loads(printed), wide)
        plain = io.StringIO()
        with redirect_stdout(plain):
            writer.print_json({"a": "ñ"})
        self.assertEqual(plain.getvalue(), '{\n  "a": "ñ"\n}\n')


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.json_text"],
}


if __name__ == "__main__":
    unittest.main()
