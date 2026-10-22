"""Conformance splitting: the engine's split of a unit over the line limit that holds code. Cuts fall inside code at a
top-level line, after a blank line first, or after code before the parameters it binds, never after a heading or a
paragraph introducing what follows; each part fits the limit; a cut inside a fence closes it and opens it again with
its info string; the parts give the unit back; and a unit with no code, within the limit or with no cut that fits has
no split."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
                            "subjects": ["kaizen_components.reprose_engine.conformance.splitting"]}

import unittest

from kaizen_components.reprose_engine.conformance import splitting

FUNCTIONS = ("Run this:\n\n```python\ndef a():\n    return 1\n\ndef b():\n    return 2\n\ndef c():\n    return 3\n\n"
             "def d():\n    return 4\n```\n")
SIGNATURE = ("```python\nconnect(\n    host,\n    port)\n```\n\n- host: the server's name\n- port: its number\n"
             "- returns: a session\n- raises: on refusal\n- blocks: until it answers\n- closes: on exit\n")
STEPS = "".join(f"step {number}\n" for number in range(1, 13))
LEAD = ("## Setup\n\nRun these steps in order\nfrom the project folder\nwith the service stopped\nas the same user\n"
        "and then check the output:\n\n")
INTRODUCED = LEAD + "```sh title=\"setup.sh\"\n" + STEPS + "```\n"


def split(text, limit):
    """A unit's parts, failing when it has no split."""

    pieces = splitting.parts(text, limit)
    if pieces is None:
        raise AssertionError(f"no split at {limit} lines")
    return pieces


def rows(piece):
    """A part's lines, blank lines at its end left out."""

    found = piece.split("\n")
    while found and not found[-1].strip():
        found.pop()
    return len(found)


class Cuts(unittest.TestCase):
    def test_a_cut_falls_at_a_top_level_code_line_after_a_blank_line(self):
        self.assertEqual(splitting.parts(FUNCTIONS, 10), [
            "Run this:\n\n```python\ndef a():\n    return 1\n\ndef b():\n    return 2\n\n```\n",
            "```python\ndef c():\n    return 3\n\ndef d():\n    return 4\n```\n"])

    def test_a_cut_between_blocks_falls_after_code_before_its_parameters(self):
        self.assertEqual(splitting.parts(SIGNATURE, 8), [
            "```python\nconnect(\n    host,\n    port)\n```\n\n",
            "- host: the server's name\n- port: its number\n- returns: a session\n- raises: on refusal\n"
            "- blocks: until it answers\n- closes: on exit\n"])

    def test_no_cut_falls_after_a_heading_or_an_introducing_paragraph(self):
        self.assertEqual(splitting.parts(INTRODUCED, 12), [
            LEAD + "```sh title=\"setup.sh\"\nstep 1\nstep 2\n```\n",
            "```sh title=\"setup.sh\"\n" + "".join(f"step {number}\n" for number in range(3, 13)) + "```\n"])

    def test_every_part_fits_the_limit_and_gives_the_unit_back(self):
        functions = "".join(f"fn f{number}() {{\n    let x = {number};\n    x + 1;\n}}\n\n" for number in range(40))
        tilde = "Output:\n\n~~~~text\n" + "".join(f"line {number}\n" for number in range(60)) + "~~~~\n"
        indented = "Intro:\n\n" + "".join(f"    line {number}\n" for number in range(70))
        for name, text in (("rust", "### Example\n\nRun this:\n\n```rust title=\"main.rs\"\n" + functions + "```\n"),
                           ("tilde", tilde), ("indented", indented), ("functions", FUNCTIONS)):
            for limit in range(8, 41, 4):
                with self.subTest(name=name, limit=limit):
                    pieces = splitting.parts(text, limit)
                    if pieces is None:
                        continue
                    self.assertGreater(len(pieces), 1)
                    self.assertTrue(all(rows(piece) <= limit and piece.endswith("\n") for piece in pieces))
                    self.assertTrue(splitting.joined(pieces, text))

    def test_a_cut_inside_a_fence_reopens_it_with_its_info_string(self):
        tilde = "Output:\n\n~~~~text\n" + "".join(f"line {number}\n" for number in range(30)) + "~~~~\n"
        pieces = split(tilde, 12)
        self.assertTrue(all(piece.startswith("~~~~text\n") for piece in pieces[1:]))
        self.assertTrue(all(piece.endswith("~~~~\n") for piece in pieces))
        indented = "Intro:\n\n" + "".join(f"    line {number}\n" for number in range(30))
        pieces = split(indented, 12)
        self.assertTrue(all(piece.startswith("    line") for piece in pieces[1:]))
        self.assertNotIn("```", "".join(pieces))


class NoSplit(unittest.TestCase):
    def test_a_unit_with_no_code_within_the_limit_or_with_no_cut_that_fits_has_none(self):
        self.assertIsNone(splitting.parts("A paragraph.\n" * 50, 10))
        self.assertIsNone(splitting.parts(FUNCTIONS, 15))
        self.assertIsNone(splitting.parts(INTRODUCED, 10))
        self.assertIsNone(splitting.parts("", 10))


class Joined(unittest.TestCase):
    def test_changed_missing_or_unended_parts_do_not_give_the_unit_back(self):
        pieces = split(FUNCTIONS, 10)
        self.assertTrue(splitting.joined(pieces, FUNCTIONS))
        self.assertFalse(splitting.joined(pieces[:1], FUNCTIONS))
        self.assertFalse(splitting.joined([pieces[0], pieces[1].replace("return 4", "return 5")], FUNCTIONS))
        self.assertFalse(splitting.joined([pieces[0], pieces[1].rstrip("\n")], FUNCTIONS))
        self.assertFalse(splitting.joined([pieces[0], pieces[1][len("```python\n"):]], FUNCTIONS))


if __name__ == "__main__":
    unittest.main()
