"""Conformance structure: physical line counting, the strict policy, the blocks that cover every byte of a Markdown
file, front matter, fence closure, and the units that close blocks over their dependencies, with the parts of an
oversized unit as its only legal cuts."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure", "subjects": [
    "kaizen_components.reprose_engine.conformance.contracts",
    "kaizen_components.reprose_engine.conformance.markdown",
    "kaizen_components.reprose_engine.conformance.units"]}

import hashlib
import unittest

from kaizen_components.reprose_engine.conformance import markdown, units
from kaizen_components.reprose_engine.conformance.contracts import Failure, canonical, lf, lines, policy

EVERY_KIND = ("---\ntitle: Queue\n# not a heading\n---\n# Queue\n\nThe worker reads each item.\n\n"
              "- size: the item count\n  - nested: kept with its item\n- wait: seconds\n\n"
              "| Name | Meaning |\n| --- | --- |\n| size | count |\n\n```python\nitem = queue.get()\n```\n\n"
              "    indented = True\n\n<div>block</div>\n\n> quoted\n\n***\n\n"
              "[a]: https://example.com/a\n[b]: https://example.com/b\n").encode()
CLOSURE = ("# One\n## Two\n### Three\nBody text.\n\nRead these:\n- first\n- second\n\n"
           "```text\nsignature(x)\n```\n| x | meaning |\n| --- | --- |\n| 1 | one |\n\nAfter.\n").encode()


def partition(case, raw, pieces):
    """Each piece starts where the one before it ends, and together they hold every byte."""

    case.assertEqual(pieces[0]["start"], 0)
    case.assertEqual([piece["end"] for piece in pieces[:-1]], [piece["start"] for piece in pieces[1:]])
    case.assertEqual(pieces[-1]["end"], len(raw))


class LineCounting(unittest.TestCase):
    def test_every_terminator_ends_a_line_and_trailing_text_is_one_more(self):
        for raw, expected in [(b"", 0), (b"\xef\xbb\xbf", 0), (b"x", 1), (b"x\n", 1), (b"\r\n\r\n", 2),
                              (b"a\rb\n", 2), (b"a\r\nb", 2), ("a\u2028b".encode(), 1), (b"\n\n\n", 3)]:
            with self.subTest(raw=raw):
                self.assertEqual(lines(raw), expected)

    def test_99_100_and_101_lines(self):
        for count in (99, 100, 101):
            self.assertEqual(lines(b"line\n" * count), count)
            self.assertEqual(lines(b"line\n" * (count - 1) + b"line"), count)

    def test_unit_lines_leave_out_the_blank_lines_that_end_a_range(self):
        self.assertEqual(units.content_lines(b"a\nb\n\n \n\t\n"), 2)
        self.assertEqual(units.content_lines(b"\n\n"), 0)

    def test_output_bytes_drop_the_byte_order_mark_and_carriage_returns(self):
        self.assertEqual(lf(b"\xef\xbb\xbfa\r\nb\rc\n"), b"a\nb\nc\n")

    def test_physical_lines_start_after_a_byte_order_mark(self):
        offsets, contents = markdown.physical_lines(b"\xef\xbb\xbf# T\r\nline\rlast")
        self.assertEqual(offsets, [3, 8, 13])
        self.assertEqual(contents, ["# T", "line", "last"])


class Policy(unittest.TestCase):
    def test_the_skill_profile_and_an_integer_limit_only(self):
        self.assertEqual(policy({"profile": "skill", "max_lines": 100}), {"profile": "skill", "max_lines": 100})
        for value in ({"profile": "skill", "max_lines": 100, "approved": True}, {"profile": "manual", "max_lines": 100},
                      {"profile": "skill", "max_lines": True}, {"profile": "skill", "max_lines": 7},
                      {"profile": "skill"}):
            with self.subTest(value=value), self.assertRaises(Failure):
                policy(value)

    def test_canonical_json_ignores_key_order(self):
        self.assertEqual(canonical({"a": 1, "b": 2}), canonical({"b": 2, "a": 1}))


class Blocks(unittest.TestCase):
    def test_every_construct_is_one_block_and_the_blocks_cover_every_byte(self):
        blocks = markdown.blocks(EVERY_KIND)
        self.assertEqual([block["kind"] for block in blocks],
                         ["front_matter", "heading", "paragraph", "list", "table", "fence", "code", "html",
                          "blockquote", "rule", "definitions"])
        partition(self, EVERY_KIND, blocks)
        self.assertTrue(all(EVERY_KIND[block["start"]:block["end"]].endswith(b"\n") for block in blocks))

    def test_front_matter_is_no_heading_and_lines_keep_their_numbers(self):
        blocks = markdown.blocks(EVERY_KIND)
        self.assertEqual((blocks[0]["start"], blocks[0]["lines"]), (0, 4))
        headings = [block for block in blocks if block["kind"] == "heading"]
        self.assertEqual([(block["text"], block["line"]) for block in headings], [("Queue", 4)])
        self.assertEqual(markdown.front_matter_lines(["---", "a: 1", "..."]), 3)
        self.assertEqual(markdown.front_matter_lines(["---", "a: 1"]), 0)
        self.assertEqual(markdown.front_matter_lines(["text", "---"]), 0)

    def test_items_rows_and_definitions_partition_their_block(self):
        blocks = {block["kind"]: block for block in markdown.blocks(EVERY_KIND)}
        listed = blocks["list"]
        self.assertEqual(len(listed["items"]), 2)
        self.assertIn(b"  - nested: kept with its item", EVERY_KIND[slice(*listed["items"][0])])
        self.assertEqual((listed["items"][0][0], listed["items"][-1][1]), (listed["start"], listed["end"]))
        table = blocks["table"]
        self.assertEqual(EVERY_KIND[slice(*table["header"])], b"| Name | Meaning |\n")
        self.assertEqual(EVERY_KIND[slice(*table["delimiter"])], b"| --- | --- |\n")
        self.assertEqual([EVERY_KIND[slice(*row)] for row in table["rows"]], [b"| size | count |\n\n"])
        definitions = blocks["definitions"]["definitions"]
        self.assertEqual([(item["label"], item["url"]) for item in definitions],
                         [("a", "https://example.com/a"), ("b", "https://example.com/b")])
        self.assertEqual(definitions[-1]["end"], len(EVERY_KIND))

    def test_a_fence_that_never_closes_is_recorded(self):
        for raw, closed in ((b"```python\nopen = True\n", False), (b"```python\nx = 1\n```\n", True),
                            (b"````\nx\n```\n", False), (b"```\nx\n`````\n", True)):
            with self.subTest(raw=raw):
                (block,) = markdown.blocks(raw)
                self.assertEqual((block["kind"], block["closed"]), ("fence", closed))

    def test_a_byte_order_mark_and_crlf_belong_to_their_blocks(self):
        raw = "\ufeff# T\r\nline\r\n\r\nnext\r\n".encode()
        blocks = markdown.blocks(raw)
        self.assertEqual([(block["kind"], block["line"]) for block in blocks],
                         [("heading", 0), ("paragraph", 1), ("paragraph", 3)])
        partition(self, raw, blocks)

    def test_space_alone_is_one_blank_block_and_nothing_is_none(self):
        self.assertEqual([block["kind"] for block in markdown.blocks(b"\n \n")], ["blank"])
        self.assertEqual(markdown.blocks(b""), [])

    def test_heading_ancestry_is_data(self):
        blocks = markdown.blocks(CLOSURE)
        self.assertEqual(blocks[3]["ancestry"], [0, 1, 2])
        self.assertEqual(blocks[1]["ancestry"], [0])


class Units(unittest.TestCase):
    def test_blocks_close_over_their_dependencies(self):
        blocks = markdown.blocks(CLOSURE)
        found = units.units(CLOSURE, blocks, 100)
        partition(self, CLOSURE, found)
        # A run of headings binds to the first content, a colon introduces its list, and a code block binds the
        # table of its parameters.
        self.assertEqual([unit["blocks"] for unit in found], [[0, 1, 2, 3], [4, 5], [6, 7], [8]])
        self.assertEqual([unit["kind"] for unit in found], ["paragraph", "list", "table", "paragraph"])
        self.assertEqual(found[2]["code"], [{"start": blocks[6]["start"], "end": blocks[6]["end"], "fenced": True,
                                             "language": "text", "closed": True}])
        self.assertEqual([item["text"] for item in found[1]["ancestry"]], ["One", "Two", "Three"])
        self.assertEqual(found[0]["ancestry"], [])

    def test_nested_lists_stay_with_their_item_and_front_matter_stands_alone(self):
        found = units.units(EVERY_KIND, markdown.blocks(EVERY_KIND), 100)
        self.assertEqual([unit["kind"] for unit in found],
                         ["front_matter", "paragraph", "list", "table", "fence", "code", "html", "blockquote", "rule",
                          "definitions"])
        self.assertIn(b"nested: kept with its item", EVERY_KIND[found[2]["start"]:found[2]["end"]])
        partition(self, EVERY_KIND, found)

    def test_an_oversized_table_splits_by_body_rows_after_its_first(self):
        raw = b"Rows:\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |\n"
        (unit,) = units.units(raw, markdown.blocks(raw), 6)
        self.assertTrue(unit["oversized"])
        self.assertEqual([raw[part["start"]:part["end"]] for part in unit["parts"]],
                         [b"Rows:\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n", b"| 3 | 4 |\n", b"| 5 | 6 |\n"])
        self.assertEqual([part["lines"] for part in unit["parts"]], [5, 1, 1])

    def test_an_oversized_list_splits_by_items_and_code_never_splits(self):
        raw = b"- one\n- two\n  more of two\n- three\n"
        (unit,) = units.units(raw, markdown.blocks(raw), 2)
        self.assertEqual([raw[part["start"]:part["end"]] for part in unit["parts"]],
                         [b"- one\n", b"- two\n  more of two\n", b"- three\n"])
        code = b"```text\n" + b"exact line\n" * 10 + b"```\n"
        (example,) = units.units(code, markdown.blocks(code), 8)
        self.assertEqual((example["oversized"], example["parts"]), (True, []))

    def test_a_unit_within_the_limit_has_no_parts(self):
        raw = b"| a |\n| --- |\n| 1 |\n| 2 |\n"
        (unit,) = units.units(raw, markdown.blocks(raw), 4)
        self.assertEqual((unit["lines"], unit["oversized"], unit["parts"]), (4, False, []))
        (larger,) = units.units(raw, markdown.blocks(raw), 3)
        self.assertEqual(len(larger["parts"]), 2)

    def test_units_record_their_hash_and_lines_without_ending_blanks(self):
        raw = b"# Title\n\nText.\n\n\n"
        (unit,) = units.units(raw, markdown.blocks(raw), 100)
        self.assertEqual((unit["start"], unit["end"], unit["lines"]), (0, len(raw), 3))
        self.assertEqual(unit["sha256"], hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
